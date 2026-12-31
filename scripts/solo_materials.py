"""Find still images by subject, verify their bytes and retain their provenance.

Callers supply a short, non-sensitive public topic, never an excerpt from the
script. Network access is opt-in. A search hit is a candidate for visual review,
not proof of what happened in the narration.
"""
from __future__ import annotations

import hashlib
import html
import http.client
import io
import ipaddress
import json
import os
import re
import socket
import ssl
import stat
import struct
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path


LOG = 'material-search.jsonl'
MAX_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 36_000_000
FORMATS = {'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}
USER_AGENT = 'UI-Motion-Fusion/1.0 (+https://github.com/3105059695-rgb/ui-motion-explainer)'
# Only the known services below may use the OS HTTPS proxy. Custom URLs
# connect to the checked IP directly, retaining hostname verification and SNI.
SERVICES = {'api.openverse.org', 'commons.wikimedia.org',
            'upload.wikimedia.org', 'live.staticflickr.com'}
_cooldown = {}
FAILURES = (OSError, ValueError, http.client.HTTPException, EOFError, SyntaxError)

# Keyword expansions are optional. Unlisted topics use the same literal search.
SYNONYMS = (
    'laptop|notebook computer|笔记本电脑|笔电', 'computer|desktop pc|电脑|计算机',
    'smartphone|mobile phone|手机|智能手机', 'camera|相机|照相机', 'robot|机器人',
    'artificial intelligence|ai|人工智能', 'keyboard|键盘', 'screen|display|屏幕|显示器',
    'factory|工厂|车间', 'office|办公室|办公区', 'warehouse|仓库|库房',
    'store|shop|门店|商店|店铺', 'restaurant|餐厅|餐馆|饭店', 'coffee|咖啡',
    'milk tea|奶茶', 'bubble tea|pearl milk tea|珍珠奶茶', 'tea|茶叶|茶水', 'bread|面包', 'food|食品|食物',
    'coffee beans|咖啡豆', 'ground coffee|咖啡粉', 'pour over coffee|手冲咖啡',
    'coffee dripper|咖啡滤杯', 'coffee filter|咖啡滤纸', 'wind turbine|风力发电机',
    'solar panel|光伏板|太阳能板', 'electric vehicle|electric car|电动汽车',
    'school|学校|校园', 'classroom|教室|课堂', 'library|图书馆', 'hospital|医院',
    'invoice|发票', 'spreadsheet|表格|电子表格', 'books|book|书本|书籍',
    'car|automobile|汽车|轿车', 'bicycle|bike|自行车|单车', 'train|火车|列车',
    'airplane|aeroplane|飞机', 'airport|机场', 'city|城市|都市', 'bridge|桥梁|大桥',
    'farm|农场|农田', 'mountain|山峰|高山', 'ocean|sea|海洋|大海',
    'forest|森林|树林', 'earth|地球', 'moon|月亮|月球', 'sun|太阳',
    'dog|犬|小狗|狗', 'cat|猫咪|小猫|猫', 'flowers|flower|鲜花|花朵',
)
ALIASES = {word: group.split('|') for group in SYNONYMS for word in group.split('|')}
INCIDENTAL = (
    r'\b(?:languages?|translations?|scripts?|signs?|signage|signboard|menus?|billboard|poster|'
    r'sticker|logos?|label|icons?|map|diagram|screenshot|leaflet|advertisement|text)\b|文字|菜单|招牌|海报|地图|标志|商标|广告',
    r'\b(?:shops?|storefronts?|stores?|parlours?|restaurants?|caf[eé]s?|malls?|stations?)\b|商场|店面|门店|店铺|餐厅',
)


def _norm(text):
    return ' '.join(re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+', unicodedata.normalize('NFKC', text).casefold()))


def _rank(query, text):
    """Match whole Latin words, intact Chinese phrases, then token combinations."""
    q, value = _norm(query), _norm(text)
    if not q or not value:
        return 0
    if q == value:
        return 100
    def contains(term):
        if re.search(r'[\u3400-\u9fff]', term):
            return term in value
        return bool(re.search(r'\b' + re.escape(term) + r's?\b', value))
    if contains(q):
        return 90
    if any(contains(word) for word in ALIASES.get(q, ())):
        return 80
    if all(any(contains(word) for word in ALIASES.get(t, [t])) for t in q.split()):
        return 65
    return 0


def _incidental(subject, title):
    # A sign or a storefront bearing an object's name rarely shows the object.
    return (any(re.search(pattern, title, re.I) and not re.search(pattern, subject, re.I)
                for pattern in INCIDENTAL) or
            bool(re.match(re.escape(subject)+r"['’]s\b", title, re.I)))


def _score(subject, topic, item):
    title = item['title']
    if _incidental(subject, title):
        return 0
    score = _rank(subject, title)
    # Independent corroboration beats a place name or a search hit on text alone.
    description = item.get('tags', '')
    if _norm(description) != _norm(title) and _rank(subject, description):
        score += 14
    if _rank(subject, item.get('categories', '')):
        score += 10
    if score < 60:
        return 0
    if not item['license'].lower().startswith('cc by'):
        score += 15
    return score-min(25, max(0, len(title)-len(topic)) // 3)


def _topic(query):
    """Block prose, identifiers, file names, addresses and accidental personal input."""
    q = unicodedata.normalize('NFKC', query).strip()
    blocked = (r'账号|密钥|口令|密码|机密|内部|私人|私有|客户|合同编号|手机号|邮箱|住址|身份证|'
               r'我[的们叫是家]|你[的们]|今天|大家好|接下来|请帮|这段|'
               r'\b(?:i|my|we|our|you|your|this|please|private|confidential|password|secret|token|api[ -]?key)\b')
    if (not re.fullmatch(r'[A-Za-z0-9\u3400-\u9fff][A-Za-z0-9\u3400-\u9fff -]{0,43}', q)
            or not re.search(r'[A-Za-z\u3400-\u9fff]', q)
            or len(q.split()) > 6 or len(re.findall(r'[\u3400-\u9fff]', q)) > 12
            or len(re.findall(r'[0-9]', q)) > 4 or re.search(r'[A-Za-z0-9]{23,}', q)
            or re.search(blocked, q, re.I)):
        raise ValueError('仅可联网查找公开主题短词，请勿传入原稿、隐私、路径或标识符')
    return q


def _url(url):
    if (not isinstance(url, str) or len(url) > 2048 or re.search(r'[\x00-\x20\\\x7f]', url)):
        raise ValueError('无效的公开 HTTPS 地址')
    p = urllib.parse.urlsplit(url)
    host = p.hostname or ''
    if (p.scheme != 'https' or p.port not in (None, 443) or p.username is not None
            or not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}', host)
            or host.endswith(('.local', '.localhost', '.lan', '.home', '.internal', '.arpa', '.test'))
            or re.search(r'(?:^|&)[^&=]*(?:key|token|signature|auth|password|secret|sig|credential|session)=',
                         urllib.parse.unquote(p.query), re.I)):
        raise ValueError('仅允许不带凭证的公开 HTTPS 地址')
    return p


def _resolve(host):
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(sock[4][0]) for sock in addresses]
    if not ips or any(not ip.is_global or ip.is_reserved or ip.is_multicast
                      or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip.is_site_local))
                      for ip in ips):
        raise ValueError('地址解析到非公开网络')
    return str(ips[0])


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('拒绝重定向')


def _body(response, limit):
    if response.status != 200:
        raise ValueError(f'HTTP {response.status}')
    size = response.headers.get('Content-Length')
    if size is not None and not 0 < int(size) <= limit:
        raise ValueError('资源大小不符合限制')
    buf = bytearray()
    deadline = time.monotonic() + 15
    while len(buf) <= limit:
        chunk = response.read(min(65536, limit + 1 - len(buf)))
        if not chunk:
            break
        buf.extend(chunk)
        if time.monotonic() > deadline:
            raise ValueError('下载超时')
    if not buf or len(buf) > limit or (size is not None and len(buf) != int(size)):
        raise ValueError('资源为空、过大或未下载完整')
    return bytes(buf)


def _get(url, limit=MAX_BYTES):
    p = _url(url)
    host = p.hostname
    address = _resolve(host)
    target = urllib.parse.quote(p.path or '/', safe='/%:@-._~!$&()*+,;=')
    if p.query:
        target += '?' + urllib.parse.quote(p.query, safe='=+&%:,/?')
    headers = {'User-Agent': USER_AGENT, 'Accept-Encoding': 'identity'}
    if host in SERVICES and urllib.request.getproxies().get('https'):
        # A fixed public service can use the system proxy, but cannot redirect
        # to another host. Do not forward a user URL to a third-party gateway.
        request = urllib.request.Request('https://' + host + target, headers=headers)
        opener = urllib.request.build_opener(_NoRedirect())
        with opener.open(request, timeout=7) as response:
            return _body(response, limit)
    connection = http.client.HTTPSConnection(host, timeout=7)
    try:
        with socket.create_connection((address, 443), timeout=7) as raw:
            connection.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            connection.request('GET', target, headers=headers)
            with connection.getresponse() as response:
                return _body(response, limit)
    finally:
        connection.close()


def _error(error):
    if isinstance(error, urllib.error.HTTPError):
        error.close()
        return f'HTTP {error.code}'
    if isinstance(error, urllib.error.URLError):
        return '联网失败 '+type(error.reason).__name__
    if isinstance(error, ValueError) and type(error) is ValueError:
        return str(error)[:140]
    return type(error).__name__


def _json(host, path, **kwargs):
    url = 'https://' + host + path + '?' + urllib.parse.urlencode(kwargs)
    data = json.loads(_get(url, 2 * 1024 * 1024))
    if isinstance(data, dict) and isinstance(data.get('error'), dict):
        code = data['error'].get('code')
        if isinstance(code, str) and re.fullmatch('[a-z0-9-]{1,60}', code):
            raise ValueError('图片库错误 '+code)
    if not isinstance(data, dict) or data.get('error'):
        raise ValueError('图片库返回错误')
    return data


def _text(value):
    return ' '.join(html.unescape(re.sub('<[^>]*>', ' ', value)).split())[:350] if isinstance(value, str) else ''


def _openverse(topic):
    data = _json('api.openverse.org', '/v1/images/', q=topic, license='cc0,pdm,by',
                 page_size=16, mature='false')
    for item in data.get('results', []):
        code = item.get('license')
        if code not in ('cc0', 'pdm', 'by') or item.get('mature'):
            continue
        label = {'pdm': 'Public Domain Mark', 'cc0': 'CC0', 'by': 'CC BY'}[code]
        version, rights = _text(item.get('license_version')), item.get('license_url') or ''
        if not (version and rights.startswith('https://creativecommons.org/')):
            continue
        yield dict(kind='openverse', url=item.get('url'), source_url=item.get('foreign_landing_url'),
                   title=_text(item.get('title')), credit=_text(item.get('creator')),
                   license=label+' '+version, license_url=rights,
                   tags=' '.join(_text(x.get('name')) for x in item.get('tags') or [] if isinstance(x, dict)))


def _commons(topic):
    # Exact file prefixes work independently of the full-text search service.
    return _commons_files(generator='allimages', gaiprefix=topic[:1].upper()+topic[1:], gailimit=24)


def _commons_search(topic):
    return _commons_files(generator='search', gsrsearch=topic+' filetype:bitmap',
                          gsrnamespace=6, gsrlimit=12)


def _commons_files(**params):
    data = _json('commons.wikimedia.org', '/w/api.php', action='query', prop='imageinfo', **params,
                 iiprop='url|extmetadata|mime|size', iiurlwidth=1280, format='json', formatversion=2)
    for row in data.get('query', {}).get('pages', []):
        if not row.get('imageinfo'):
            continue
        info = row['imageinfo'][0]
        if info.get('mime') not in ('image/jpeg', 'image/png', 'image/webp'):
            continue
        meta = info.get('extmetadata') or {}
        def field(k):
            return _text(meta.get(k, {}).get('value'))
        rights = field('LicenseShortName')
        if not re.fullmatch(r'Public domain|CC0(?: 1.0)?|CC BY [1-4]\.\d', rights, re.I):
            continue
        licence_url = field('LicenseUrl').replace('http://creativecommons.org/', 'https://creativecommons.org/')
        yield dict(kind='commons', url=info.get('thumburl') or info.get('url'),
                   source_url=info.get('descriptionurl'), title=field('ObjectName') or _text(row.get('title')),
                   credit=field('Artist'), license=rights, license_url=licence_url or info.get('descriptionurl'),
                   tags=field('ImageDescription'), categories=field('Categories'))


def _valid_credit(item):
    _url(item['url'])
    _url(item['source_url'])
    if item.get('license_url'):
        _url(item['license_url'])
    for key in ('credit', 'license'):
        if (not isinstance(item.get(key), str) or
                item[key].strip().lower() in {'', 'unknown', 'n/a', 'none', '未知', '待核', '不明'}):
            raise ValueError('需填写可核对的署名与许可')


def search_candidates(query: str, *, online=False, limit=8, attempts=None):
    """Return ranked public image records, without downloading the images."""
    if not online or limit <= 0:
        return []
    log = [] if attempts is None else attempts
    try:
        subject = _topic(query)
    except ValueError as exc:
        log.append({'step': 'topic', 'error': _error(exc)})
        return []
    alternates = [a for a in ALIASES.get(_norm(subject), ()) if a.isascii() and a != _norm(subject)]
    topics = [subject]+alternates[:1]
    found = {}
    deadline = time.monotonic()+18
    for topic in topics:
        providers = [(_openverse, topic), (_commons, topic)]
        if topic.isascii() and topic.title() != topic[:1].upper()+topic[1:]:
            providers.append((_commons, topic.title()))
        providers.append((_commons_search, topic))
        for search, term in providers:
            step = {'step': search.__name__.lstrip('_'), 'topic': term}
            if (term != topic or search is _commons_search) and any(s >= 92 for s, _ in found.values()):
                break
            log.append(step)
            provider = 'openverse' if search is _openverse else 'commons'
            if _cooldown.get(provider, 0) > time.monotonic():
                step['error'] = '图片库暂时限流'
                continue
            if time.monotonic() > deadline:
                step['error'] = '本次检索超时'
                break
            before = len(found)
            try:
                for item in search(term):
                    try:
                        _valid_credit(item)
                    except ValueError:
                        continue
                    score = _score(subject, topic, item)
                    if not score:
                        continue
                    item.pop('tags', None)
                    item.pop('categories', None)
                    found.setdefault(item['url'], (score, item))
                step['candidates'] = len(found)-before
            except FAILURES + (KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                    retry = (exc.headers or {}).get('Retry-After', '')
                    _cooldown[provider] = time.monotonic()+(int(retry) if re.fullmatch(r'[0-9]{1,6}', retry) else 120)
                step['error'] = _error(exc)
            if len(found) >= limit and any(not i['license'].lower().startswith('cc by') for _, i in found.values()):
                break
        if any(score >= 92 for score, _ in found.values()):
            break
    return [item for _, item in sorted(found.values(), key=lambda pair: -pair[0])[:limit]]


def _inspect(payload):
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError('缺少 Pillow，无法验证图片') from exc
    try:
        with Image.open(io.BytesIO(payload), formats=tuple(FORMATS)) as image:
            w, h = image.size
            fmt = FORMATS[image.format]
            if min(w, h) < 8 or w*h > MAX_PIXELS or getattr(image, 'is_animated', False):
                raise ValueError('尺寸异常或非静态图片')
            image.verify()
        # verify() checks headers/structure. Decode pixels too, including JPEG.
        with Image.open(io.BytesIO(payload), formats=tuple(FORMATS)) as image:
            image.load()
            if 'A' in image.getbands() and not image.getchannel('A').getbbox():
                raise ValueError('整张图片透明')
    except (Image.DecompressionBombError, Image.UnidentifiedImageError, OverflowError,
            TypeError, KeyError, IndexError, struct.error) as exc:
        raise ValueError('图片格式或尺寸无效') from exc
    return w, h, fmt


def _linked(path):
    return path.is_symlink() or (os.name == 'nt' and path.exists() and
        bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _read(path):
    if _linked(path) or not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError('图片不是普通文件、为空或超过大小限制')
    with path.open('rb') as stream:
        payload = stream.read(MAX_BYTES+1)
    if not 0 < len(payload) <= MAX_BYTES:
        raise ValueError('图片大小不符合限制')
    return payload


def _local(query, roots, folder, attempts):
    ranked = []
    for root in roots:
        root = Path(root).expanduser().resolve()
        if not root.is_dir():
            attempts.append({'step': 'local', 'error': '指定目录不存在'})
            continue
        for base, dirs, files in os.walk(root):
            directory = Path(base)
            dirs[:] = sorted(name for name in dirs if not name.startswith('.')
                             and not _linked(directory/name) and directory/name != folder)
            for name in files:
                path = directory/name
                if (name.startswith('.') or path.suffix.lower() not in ('.png','.jpg','.jpeg','.webp')
                        or (directory == folder and re.fullmatch('[a-f0-9]{64}', path.stem))):
                    continue
                score = _rank(query, path.stem) or _rank(query, directory.name+' '+path.stem) // 2
                if score:
                    ranked.append((-score, path))
    attempts.append({'step': 'local', 'candidates': len(ranked)})
    for _, path in sorted(ranked):
        yield path


def _exclusions(values):
    excluded = set()
    for value in values:
        if isinstance(value, Mapping):
            excluded.update(str(value.get(k, '')) for k in ('sha256','path','url','source_url'))
        else:
            excluded.add(str(value))
    excluded.discard('')
    return excluded


def _previous(log, query, url, excluded, allow_local):
    if not log.is_file():
        return
    matches = {}
    with log.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            try:
                record = json.loads(line)
                item = record['asset']
                digest = item['sha256']
                if (not re.fullmatch('[a-f0-9]{64}', digest) or digest in excluded
                        or item['kind'] not in ('local', 'openverse', 'commons', 'provided')
                        or (not url and item['kind'] in ('openverse', 'commons') and _incidental(query, item['title']))
                        or (url and item.get('url') != url) or (not url and item['query'].casefold() != query.casefold())
                        or item.get('url') in excluded or item['source_url'] in excluded):
                    continue
                if item['kind'] == 'local':
                    if not allow_local or not item['source_url'].startswith('file:'):
                        continue
                else:
                    _valid_credit(item)
                matches.pop(digest, None)
                matches[digest] = item
            except FAILURES + (KeyError, TypeError, AttributeError, RecursionError):
                continue
    for digest, item in reversed(matches.items()):
        try:
            ext = Path(item['path']).suffix
            if ext not in FORMATS.values():
                continue
            path = log.parent / (digest+ext)
            if str(path) in excluded:
                continue
            payload = _read(path)
            if hashlib.sha256(payload).hexdigest() != digest:
                continue
            w, h, fmt = _inspect(payload)
            if fmt == ext:
                return dict(item, path=str(path), query=query, width=w, height=h)
        except FAILURES + (KeyError, TypeError):
            continue


def _store(payload, folder, query, meta, excluded):
    digest = hashlib.sha256(payload).hexdigest()
    if digest in excluded:
        raise ValueError('本次已使用同一图片')
    w, h, ext = _inspect(payload)
    if meta['kind'] in ('openverse', 'commons') and (max(w,h) < 640 or min(w,h) < 240):
        raise ValueError('图片分辨率过低')
    path = folder/(digest+ext)
    if str(path) in excluded:
        raise ValueError('本次已使用同一图片')
    try:
        with path.open('xb') as stream:
            stream.write(payload)
    except FileExistsError:
        if _read(path) != payload:
            raise ValueError('缓存内容与哈希不符，保留原文件')
    return dict(meta, query=query, path=str(path), sha256=digest, width=w, height=h)


def obtain(query: str, folder: Path, *, roots=(), online=False, url=None, source_url=None,
           credit=None, license_name=None, exclude=()) -> dict | None:
    """Try named local roots, project cache, then anonymous public search.

    For a specific online image supply all four URL/attribution fields. The
    supplied licence and credit are user/agent data, not inferred permissions.
    The JSONL receipt distinguishes a miss from a network or decoding error.
    """
    folder = Path(folder).expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    log = folder/LOG
    if _linked(log):
        raise ValueError('素材来源记录不能是链接')
    excluded = _exclusions((exclude,) if isinstance(exclude, (str, Path, Mapping)) else exclude)
    attempts = []
    query = query.strip()
    def finish(asset=None, status='miss'):
        private = any(entry['step']=='topic' for entry in attempts)
        record = dict(at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                      query='' if private else query, status=status, attempts=attempts, asset=asset)
        with log.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False)+'\n')
        return asset

    if not query:
        attempts.append({'step':'topic', 'error':'请提供明确的素材主题'})
        return finish()
    if isinstance(roots, (str, Path)):
        roots = [roots]
    for path in _local(query, roots, folder, attempts):
        if str(path) in excluded or path.as_uri() in excluded:
            continue
        try:
            meta = dict(kind='local', source_url=path.as_uri(), title=path.stem,
                        license='用户提供，未核验公开授权', credit='用户提供')
            asset = _store(_read(path), folder, query, meta, excluded)
        except FAILURES as exc:
            attempts.append({'step':'local', 'error':_error(exc)})
            continue
        return finish(asset, 'stored')
    if url is not None:
        specified = dict(kind='provided', url=url, title=query, source_url=source_url,
                         credit=credit, license=license_name)
        try:
            _valid_credit(specified)
        except ValueError as exc:
            attempts.append({'step':'provided', 'error':_error(exc)})
            return finish()
    previous = _previous(log, query, url, excluded, allow_local=not roots)
    if previous:
        if url is not None:
            previous.update(specified)
            previous.pop('license_url', None)
        return finish(previous, 'cached')
    if not online:
        attempts.append({'step':'online', 'error':'未启用联网'})
        return finish()
    candidates = [specified] if url is not None else search_candidates(query, online=True, attempts=attempts)
    deadline = time.monotonic()+25
    for candidate in candidates:
        if candidate['url'] in excluded or candidate['source_url'] in excluded:
            continue
        if time.monotonic() > deadline:
            attempts.append({'step':'download','error':'本次候选下载超时'})
            break
        try:
            _valid_credit(candidate)
            _resolve(_url(candidate['source_url']).hostname)
            asset = _store(_get(candidate['url']), folder, query, candidate, excluded)
        except FAILURES as exc:
            attempts.append({'step':'download', 'source':candidate['kind'], 'error':_error(exc)})
            continue
        return finish(asset, 'stored')
    return finish()
