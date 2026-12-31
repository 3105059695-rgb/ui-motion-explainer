# Adapted from Onyx UI Cut 16.6.0, scripts/fred_paper.py.
# See this package's __init__.py for scope, attribution and changes.
from functools import lru_cache
import json
from PIL import Image, ImageDraw, ImageFilter
from .paint import glyph, put, text, lerp, smooth as S


def validate(d):

    def check(v, n, k):
        if not isinstance(v, str) or not v.strip() or len(v) > n or (not v.replace('\u3000', ' ').isprintable()):
            raise ValueError(f'{k} 需要 1 到 {n} 个可打印字符')

    def seq(v, lo, hi, k):
        if not isinstance(v, list) or not lo <= len(v) <= hi:
            raise ValueError(f'{k} 需要 {lo} 至 {hi} 项')
        return v
    if not isinstance(d, dict):
        raise ValueError('paper 需要对象')
    for k, n in [('title', 26), ('source', 64), ('note', 56), ('context', 36), ('quote', 26)]:
        check(d.get(k), n, k)
    for k, m, n in [('sections', 3, 28), ('intro', 3, 46), ('headers', 4, 10), ('after', 2, 36)]:
        for v in seq(d.get(k), m, m, k):
            check(v, n, k)
    for r in seq(d.get('rows'), 2, 5, 'rows'):
        for v in seq(r, 4, 4, 'row'):
            check(v, 10, 'row')
    if type(d.get('pick')) is not int or not 0 <= d['pick'] < len(d['rows']):
        raise ValueError('pick 应为从 0 开始的有效行号')
    for r in seq(d.get('sources'), 1, 64, 'sources'):
        name, body = seq(r, 2, 2, 'source')
        check(name, 26, '文件名')
        check(body, 48, '摘要')
K = '#17171b'
GRAY = '#56565d'
W = 1920
B = Image.Resampling.BILINEAR


def left(z, x, y, s, size, w=470, c=K, limit=1620):
    p = glyph(s, size, w, c, limit)
    put(z, p, x + p.width / 2, y)
    return p.width


def cells(z, labels, y, head=False):
    for i, v in enumerate(labels):
        text(z, v, 318 + 428 * i, y, 48 if head else 58, 700 if head else 490, K, 388)


def document(d):
    z = Image.new('RGB', (1920, 2470), 'white')
    draw = ImageDraw.Draw(z)
    left(z, 108, 108, d['source'], 32, 510, GRAY)
    draw.line((108, 154, 1812, 154), K, 2)
    left(z, 108, 293, d['title'], 100, 840)
    left(z, 108, 465, d['sections'][0], 59, 750)
    for i, v in enumerate(d['intro']):
        left(z, 112, 577 + 83 * i, v, 47)
    left(z, 108, 916, d['sections'][1], 59, 750)
    draw.line((104, 1002, 1816, 1002), K, 5)
    cells(z, d['headers'], 1068, True)
    draw.line((104, 1134, 1816, 1134), K, 2)
    for i, r in enumerate(d['rows']):
        cells(z, r, 1204 + i * 128)
    y = 1140 + 128 * len(d['rows'])
    draw.line((104, y, 1816, y), K, 5)
    left(z, 110, y + 63, d['note'], 36, 440, GRAY)
    left(z, 108, y + 219, d['sections'][2], 59, 750)
    spans = [left(z, 112, y + 330, d['context'], 46)]
    length = left(z, 112, y + 438, d['quote'], 66, 750, limit=1696)
    for i, s in enumerate(d['after']):
        spans.append(left(z, 112, y + 549 + 81 * i, s, 46))
    return (z, y + 438, length, max(*spans, length))


def shadow(z, r=15):
    m = r * 3
    p = Image.new('RGBA', (z.width + 2 * m, z.height + 2 * m), (18, 21, 27, 0))
    a = p.getchannel('A')
    ImageDraw.Draw(a).rectangle((m, m + r, z.width + m, z.height + m + r), 55)
    p.putalpha(a.filter(ImageFilter.GaussianBlur(r)))
    p.paste(z, (m, m))
    return p


def wall_page(d, i, master):
    title, abstract = d['sources'][i % len(d['sources'])]
    p = Image.new('RGB', (480, 618), 'white')
    pen = ImageDraw.Draw(p)
    left(p, 26, 36, title, 28, 780, limit=420)
    pen.line((28, 66, 452, 66), K, 2)
    for j in range(2):
        left(p, 26, 89 + 24 * j, abstract[24 * j:24 * (j + 1)], 16, limit=421)
    chunks = [(440, 810), (903, 1560), (1696, 2180)]
    y = 151
    for j in range(3):
        a, b = chunks[(j + i) % 3]
        stub = master.crop((108, a, 1812, b)).resize((423, (b - a) // 4), Image.Resampling.LANCZOS)
        p.paste(stub, (28, y))
        y += stub.height + 22
    text(p, str(i + 1), 240, 581, 16, 450)
    return shadow(p, 10)


def warp(p, w, h, slant):
    w, h = (max(1, round(w)), max(1, round(h)))
    g = 2 * slant / (1 - slant)
    scale = p.height * (1 + abs(slant)) / (1 + slant)
    return p.transform((w, h), Image.Transform.PERSPECTIVE, (p.width * (1 + g) / w, 0, 0, p.height * 0.5 * g / w, scale / h, (p.height - scale) * 0.5, g / w, 0), B)


@lru_cache(maxsize=2)
def build(key):
    d = json.loads(key)
    validate(d)
    p, q, l, span = document(d)
    backing = Image.new('RGB', (1, 1080))
    for y in range(1080):
        k = int(13 * ((y - 420) / 660) ** 2)
        backing.putpixel((0, y), (251 - k, 252 - k, 253 - k))
    background = backing.resize((1920, 1080))
    stack = []
    pages = [wall_page(d, i, p) for i in range(min(18, len(d['sources'])))]
    for j in range(3):
        for c in (-3, -2, -1, 0, 1, 2, 3):
            if j == 1 and c == 0:
                continue
            i = len(stack)
            h = 325 + abs(c) ** 2 * 19
            x = 960 + c * (260 + abs(c) ** 2 * 11)
            y = 495 + (j - 1) * h * 0.985
            card = warp(pages[i % len(pages)], h * 0.79, h * 1.1, c * 0.028)
            stack.append((card, x, y, abs(c) * 0.115 + j * 0.065 + (c > 0) * 0.055))
    return dict(sheet=p, quote=q, length=l, span=span, base=background, stack=stack, main=shadow(p.resize((720, 926), Image.Resampling.LANCZOS), 20))


def wall(z, t, r, d):
    gone = S(t, 1.6, 2.67)
    for card, x, y, start in r['stack']:
        k = 1 - S(t, start - 0.25, start + 0.58)
        put(z, card, x + (x - 960) * gone * 0.67 + k * (x - 960) * 0.12, y + (y - 495) * gone * 0.67 + k * (260 if x > 960 else -250), (1 - k * 0.64) * (1 - gone) * (1 - 0.53 * S(t, 0.98, 1.71)))
    pop = S(t, 0.92, 1.95)
    zoom = S(t, 2.16, 3.19)
    w = lerp(232 + pop * 371, 1920, zoom)
    y = lerp(495 - pop * 51, 1235, zoom)
    if w < 920:
        p = r['main'].resize((round(w * 7 / 6), round(w * 1046 / 720)), B)
        put(z, p, 960, y)
    else:
        p = r['sheet']
        leftx = round(960 - w * 0.5)
        top = round(y - w * 1235 / 1920)
        if leftx > 0:
            z.paste('#e5e5e8', (leftx - 3, top - 2, 1923 - leftx, 1080))
        z.paste(p.resize((round(w), 1080 - top), B, box=(0, 0, 1920, min(2470, (1080 - top) * 1920 / w))), (leftx, top))
    text(z, d['title'], 960, y + w * 0.643 + 58, 55, 800, K, 1200, pop * (1 - S(t, 2.07, 2.3)))


def lifted(z, p, d, t, scroll):
    amount = S(t, 4.91, 5.61) * (1 - S(t, 8.59, 9.23))
    if amount <= 0:
        return
    y0, y1 = (1068 - scroll, 1204 + d['pick'] * 128 - scroll)
    h0 = lerp(y0, 397, amount)
    h1 = lerp(y1, 578, amount)
    z.paste('white', (0, 0, 1920, 1080), Image.new('L', z.size, round(198 * amount)))
    strip = Image.new('RGB', (1712, round(h1 - h0) + 156), 'white')
    strip.paste(p.crop((104, 1002, 1816, 1136)), (0, 0))
    strip.paste(p.crop((104, 1136 + d['pick'] * 128, 1816, 1264 + d['pick'] * 128)), (0, round(h1 - h0) - 2))
    pen = ImageDraw.Draw(strip)
    pen.line((0, strip.height - 6, 1712, strip.height - 6), K, 5)
    select = S(t, 5.3, 5.68) * (1 - S(t, 8.48, 8.84))
    pos = 428 * (S(t, 6.04, 6.53) + S(t, 6.79, 7.29) + S(t, 7.6, 8.12))
    bright = strip.crop((round(pos), 0, round(pos) + 428, strip.height))
    strip = Image.blend(strip, Image.new('RGB', strip.size, 'white'), select * 0.69)
    cy = h0 - 66 + strip.height * 0.5
    put(z, shadow(strip, 17), 960, cy, amount)
    if select:
        col = bright.resize((round(428 + select * 41), round(strip.height + select * 31)), B)
        put(z, shadow(col, 12), 318 + pos, cy - 6, select)


def frame(t, d):
    r = build(json.dumps(d, ensure_ascii=False))
    if t < 3.19:
        z = r['base'].copy()
        wall(z, t, r, d)
        return z
    p = r['sheet']
    q = r['quote']
    w = r['length']
    scroll = round((590 + 64 * len(d['rows'])) * S(t, 3.24, 4.46))
    focus = S(t, 9.12, 9.98)
    if focus:
        mag = lerp(1, min(1.7, 1670 / r['span']), focus)
        x = lerp(960, 112 + r['span'] * 0.5, focus)
        y = lerp(540 + scroll, q + 52, focus)
        z = p.transform((1920, 1080), Image.Transform.AFFINE, (1 / mag, 0, x - 960 / mag, 0, 1 / mag, y - 540 / mag), B, fillcolor='white')
        ink = S(t, 9.58, 10.36)
        if ink:
            a = round(960 + (96 - x) * mag)
            b = round(540 + (q - 52 - y) * mag)
            region = (a, b, a + round((w + 32) * mag * ink), b + round(104 * mag))
            cut = z.crop(region)
            cut = cut.point([round(i * v / 255) for v in (226, 216, 255) for i in range(256)])
            z.paste(cut, region)
    else:
        z = p.crop((0, scroll, 1920, 1080 + scroll))
        lifted(z, p, d, t, scroll)
    return z
