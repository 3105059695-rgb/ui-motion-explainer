"""Resume, inspect and cut a real demonstration against a speaker's original timeline."""
import json
import math
from pathlib import Path
import tempfile

import pair_alignment
import pair_render
import project_io
import solo_runtime
from project_io import digest


STATE = 'pair-edit.json'
PAGE = 'pair-review.html'
SCHEMA = 'ui-motion-fusion/pair/1'
INPUTS = ('source', 'demo', 'srt', 'demo_srt')
CLOCK = ('line', 'phrase', 'at_ms', 'in_ms', 'duration_ms')


def arguments(parser):
    parser.add_argument('--check', action='store_true', help='Check this machine without creating a project.')
    parser.add_argument('--captions', action='store_true', help='按随包定稿字体和主片 SRT 烧录字幕，需要 Pillow。')
    for label, text in [('project', '独立双片工程目录'), ('source', '带原声的主片'),
                        ('demo', '实录、演示或渲染好的 UI 动作片'),
                        ('srt', '主片对白 SRT'), ('demo-srt', '演示片 SRT，可选'),
                        ('cuts', '工作台导出的完整剪点 JSON'), ('out', '新 MP4 文件，仅在剪点可用时导出')]:
        parser.add_argument('--' + label, type=Path, help=text)
    parser.add_argument('--onyx-timeline', type=Path, action='append', help='从黑曜 16.6 双片 timeline.json 读取剪点，可重复')


def load(path):
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError(f'{path.name} 须为 JSON 对象。')
    return value


def milliseconds(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError('黑曜时间码无效。')
    return round(1000*value)


def onyx_cut(plan, files, voice):
    """Read data only. Ignore file paths, commands and render settings from other programs."""
    try:
        return _onyx_cut(plan, files, voice)
    except (TypeError, KeyError, IndexError, OverflowError) as exc:
        raise ValueError('黑曜时间线缺少有效的原片摘要、字幕或剪点。') from exc


def _onyx_cut(plan, files, voice):
    for their, ours in [('source', 'source'), ('demo', 'demo'), ('subtitles', 'srt')]:
        if plan['inputs'][their]['sha256'] != files[ours]['sha256']:
            raise ValueError('黑曜工程与本次原始文件不符，请核对 ' + their)
    m = plan.get('match')
    if not m or plan.get('estimated') is not False:
        raise ValueError('黑曜工程缺少真实字幕时间或演示剪点，请先校时。')
    origin = milliseconds(plan['start'])
    at = origin + milliseconds(m['start'])
    duration = milliseconds(m['end']) - milliseconds(m['start'])
    point = milliseconds(m['source_start'])
    if duration <= 0 or abs(milliseconds(m['source_end']) - point - duration) > 2:
        raise ValueError('黑曜工程演示与原话时长不等，不能自动变速。')
    line = m['line']
    if type(line) != int or not 1 <= line <= len(plan['subtitles']):
        raise ValueError('黑曜工程缺少关联原句。')
    a, b, text = plan['subtitles'][line-1]
    same = lambda s: ''.join(s.split()) if isinstance(s, str) else ''
    row = next((r for r in voice if r['start_ms'] <= at < r['end_ms']), None)
    if (not row or same(row['text']) != same(text) or same(m['text']) != same(text)
            or not milliseconds(a) <= at-origin < milliseconds(b)
            or at-origin+duration > milliseconds(b)+2 or at+duration > row['end_ms']):
        raise ValueError('黑曜截段与原话错位或跨句，请核对原始 SRT。')
    return dict(line=row['id'], phrase=row['text'], at_ms=at, in_ms=point, duration_ms=duration,
                status='review', reason='黑曜工程导入，' + ('请核对画面' if m.get('verified') is True else '原工程待核对'))


def validate(cuts, voice, demo_ms, suggested):
    if not isinstance(cuts, list):
        raise ValueError('cuts 应为按主片时间排序的数组。')
    exact = {tuple(c[k] for k in CLOCK) for c in suggested if c['status'] == 'matched'}
    rows = {v['id']: v for v in voice}
    seen = set()
    previous = None
    for i, c in enumerate(cuts, 1):
        msg = f'剪点 {i} '
        if not isinstance(c, dict) or any(type(c.get(k)) != int for k in ('line','at_ms','in_ms','duration_ms')):
            raise ValueError(msg + '需要原句编号与两端的整数毫秒。')
        row, phrase = rows.get(c['line']), c.get('phrase')
        if not row or not isinstance(phrase, str) or not phrase.strip() or phrase not in row['text']:
            raise ValueError(msg + '找不到对应原话。')
        at, pos, span = c['at_ms'], c['in_ms'], c['duration_ms']
        status = c.get('status')
        if status not in ('confirmed', 'matched', 'review'):
            raise ValueError(msg + '请标明 review、matched 或 confirmed。')
        if status == 'matched' and tuple(c[k] for k in CLOCK) not in exact:
            raise ValueError(msg + '已改动自动匹配结果，请看过两端后显式确认。')
        if not (row['start_ms'] <= at < at+span <= row['end_ms'] and 0 <= pos < pos+span <= demo_ms):
            raise ValueError(msg + '越出原句或演示素材。跨句动作请在句界拆开并填写同一个 handoff。')
        if span < 600 and status != 'review':
            raise ValueError(msg + '少于 600 毫秒，结果难以辨认。')
        if previous and previous['at_ms'] + previous['duration_ms'] > at:
            raise ValueError(msg + '时间倒序或压住了上一条。')
        if c.get('layout') not in ('split','focus','full'):
            raise ValueError(msg + '请指定 split、focus 或 full。')
        if c['layout'] == 'focus':
            f = c.get('focus')
            if (not isinstance(f, list) or len(f) != 4 or
                    any(type(n) not in (int, float) or not 0 <= n <= 1 for n in f) or
                    min(f[2:]) < .02 or f[0]+f[2] > 1.000001 or f[1]+f[3] > 1.000001):
                raise ValueError(msg + '请框选有效演示区域 [x,y,w,h]，每边至少 2%。')
        else:
            c.pop('focus', None)
        tag = c.get('handoff') or ''
        if not isinstance(tag, str) or tag.strip() != tag:
            raise ValueError(msg + '交接代号无效。')
        if tag:
            if tag in seen:
                if (previous.get('handoff') != tag or previous['at_ms'] + previous['duration_ms'] != at
                        or previous['in_ms'] + previous['duration_ms'] != pos
                        or any(previous.get(k) != c.get(k) for k in ('layout', 'focus'))):
                    raise ValueError(msg + '连续动作需要两端时间首尾相接、布局和取景相同。')
            elif i == len(cuts) or not isinstance(cuts[i],dict) or cuts[i].get('handoff') != tag:
                raise ValueError(msg + '交接代号需用于相邻的至少两条剪点。')
            seen.add(tag)
        previous = c


def summary(folder, state, at=None):
    cuts = state['cuts']
    pending = [c for c in cuts if c['status'] == 'review']
    output = state.get('output')
    if output:
        movie = folder/output['path']
        if not movie.is_file() or digest(movie) != output['sha256']:
            output = None
    status = ('needs-timing' if not state['voice'] else 'needs-cuts' if not cuts
              else 'needs-review' if pending else 'rendered' if output else 'ready')
    response = dict(status=status, project=str(folder), revision=state['revision'],
                    board=str(folder/PAGE), edit=str(folder/STATE), cuts=len(cuts),
                    review_count=len(pending), review=pending[:6], output=output,
                    next={'needs-timing':'先听原声，取得已对时的主片 SRT，再向同一工程传 --srt。',
                          'needs-cuts':'打开工作台，选原句和真实动作区间，保存剪点，传 --cuts。',
                          'needs-review':'看两端的原片，修正、确认或移除待核对项，传 --cuts。',
                          'ready':'传 --out 新文件.mp4 导出试剪。',
                          'rendered':'按原速带声连看转场、触发词和结果，检查手机可读性。'}[status])
    if at is not None:
        t = project_io.milliseconds(at)
        if t >= state['duration_ms']:
            raise ValueError('时间超出主片。')
        response['voice'] = [r for r in state['voice'] if r['start_ms'] <= t < r['end_ms']]
        response['active'] = [dict(c, demo_at_ms=c['in_ms'] + t - c['at_ms']) for c in cuts
                              if c['at_ms'] <= t < c['at_ms']+c['duration_ms']]
    return response


def read_state(folder):
    state = load(folder/STATE)
    if state.get('schema') != SCHEMA:
        raise ValueError('请选择独立双片工程目录。')
    for f in state['files'].values():
        if digest(folder/f['path']) != f['sha256']:
            raise ValueError('素材已变化，请核对后另建工程。')
    if state['revision'] != revision(state):
        raise ValueError('工程内容已被改动，请从工作台或 --cuts 更新剪点。')
    return state


def revision(state):
    return project_io.signature({k:v for k,v in state.items() if k not in ('revision','output')})


def write_page(folder, state):
    page = folder/PAGE
    if page.is_symlink():
        raise ValueError('不覆盖链接。')
    model = {k: state[k] for k in ('duration_ms','demo_duration_ms','voice','demo_cues','cuts','revision')}
    for key in ('source','demo'):
        model[key] = (folder/state['files'][key]['path']).resolve().as_uri()
    model['output'] = (folder/state['output']['path']).resolve().as_uri() if state.get('output') else None
    template = pair_render.TEMPLATE.read_text(encoding='utf-8')
    if template.count('__PAIR_JSON__') != 1:
        raise ValueError('双片工作台模板不完整。')
    body = json.dumps(model, ensure_ascii=False).replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=folder, delete=False) as stream:
        stream.write(template.replace('__PAIR_JSON__', body))
    Path(stream.name).replace(page)


def command(args):
    solo_runtime.activate_media_tools()
    if args.check:
        return pair_render.check(captions=args.captions)
    if not args.project:
        raise ValueError('请指定 --project 双片工程目录。')
    if args.cuts and args.onyx_timeline:
        raise ValueError('一次只导入一份剪点表，或一组黑曜时间线。')
    folder = args.project.resolve()
    folder.mkdir(exist_ok=True, parents=True)
    if any((folder/f).exists() for f in (project_io.STATE, project_io.PLAN, 'solo-edit.json')):
        raise ValueError('已有单片工程，请给双片剪辑单独建一个子目录。')
    with project_io.plan_lock(folder):
        old = read_state(folder) if (folder/STATE).exists() else {}
        if not old and (folder/PAGE).exists():
            raise ValueError('已有同名页面，请选用独立目录。')
        files = dict(old.get('files', {}))
        for key in INPUTS:
            path = getattr(args, key)
            if path:
                info = dict(path=project_io.relative(folder, path), sha256=digest(path))
                if key in files and info != files[key]:
                    raise ValueError('不能在已有工程中替换源文件，请另建目录。')
                files[key] = info
        if not {'source', 'demo'}.issubset(files) or files['source']['sha256'] == files['demo']['sha256']:
            raise ValueError('需要不同的 --source 口播原片和 --demo 实际演示。')
        paths = {k: folder/v['path'] for k,v in files.items()}
        if any(p.resolve() in (folder/STATE,folder/PAGE) for p in paths.values()):
            raise ValueError('输入文件名与工程保留名称冲突。')
        tools = pair_render.check(captions=args.captions)
        if not tools['ready']:
            raise ValueError(tools['next'] + ' ' + ', '.join(tools['missing']))
        talk, screen = pair_render.probe(paths['source'], True), pair_render.probe(paths['demo'])
        def cues(key, meta):
            if key not in paths:
                return []
            return pair_alignment.validate_cues(project_io.parse_srt(paths[key]), meta['duration_ms'], key)
        voice, demo_cues = cues('srt', talk), cues('demo_srt', screen)
        layout = 'split' if (talk['width'] < talk['height']) != (screen['width'] < screen['height']) else 'full'
        suggestions = pair_alignment.suggest(voice, demo_cues) if voice and demo_cues else []
        # An explicitly emptied edit must stay empty when reopened.
        seed = not old or (not old['cuts'] and set(files) != set(old['files']))
        cuts = [dict(c) for c in suggestions] if seed else old['cuts']
        if args.cuts:
            incoming = load(args.cuts)
            if incoming.get('revision') != old.get('revision'):
                raise ValueError('这份工作台剪点已过期，请打开当前工程后重新核对。')
            cuts = incoming['cuts']
        elif args.onyx_timeline:
            if not voice:
                raise ValueError('导入黑曜时间线需原始口播 SRT。')
            cuts = sorted([onyx_cut(load(p), files, voice) for p in args.onyx_timeline], key=lambda c:c['at_ms'])
        if isinstance(cuts, list):
            for c in cuts:
                if isinstance(c, dict):
                    c.setdefault('layout', layout)
        validate(cuts, voice, screen['duration_ms'], suggestions)
        for c in cuts:
            if c['status'] == 'matched' or (args.out and c['status'] == 'confirmed'):
                warning = pair_render.inspect_motion(paths['demo'], screen, c,
                    reframe=seed and not args.cuts and layout=='split' and c['status']=='matched')
                if warning:
                    if c['status'] == 'matched' or '纯色' in warning or '帧不足' in warning:
                        c.update(status='review', reason=warning)
                    else:
                        c['warning'] = warning
        validate(cuts, voice, screen['duration_ms'], suggestions)
        state = dict(schema=SCHEMA, files=files, duration_ms=talk['duration_ms'],
                     demo_duration_ms=screen['duration_ms'], voice=voice, demo_cues=demo_cues, cuts=cuts)
        state['revision'] = revision(state)
        if old.get('revision') == state['revision'] and old.get('output') and summary(folder, old)['output']:
            state['output'] = old['output']
        project_io.write_atomic(folder/STATE, state)
        write_page(folder, state)
        if args.out and cuts and all(c['status'] != 'review' for c in cuts):
            receipt = pair_render.render(paths['source'],paths['demo'],talk,screen,cuts,args.out,
                                         voice if args.captions else None)
            state['output'] = dict(path=project_io.relative(folder,args.out),sha256=digest(args.out),**receipt)
            project_io.write_atomic(folder/STATE, state)
            write_page(folder, state)
        return summary(folder, state)
