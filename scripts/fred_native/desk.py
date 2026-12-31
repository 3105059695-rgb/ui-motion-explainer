# Adapted from Onyx UI Cut 16.6.0, scripts/fred_desk.py.
# See this package's __init__.py for scope, attribution and changes.
from functools import lru_cache
import math
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance
from .paint import glyph, put, text, box, smooth as E, clamp, lerp as L
K = '#1A1A1D'
V = '#D7C4FF'
P = '#8963D8'
W = '#FFFFFF'


def validate(d):

    def short(x, n):
        return isinstance(x, str) and x.isprintable() and (x.strip() and len(x) <= n)
    n = d.get('number')
    if not (isinstance(n, str) and n.isascii() and n.isdigit() and (len(n) == 2)):
        raise ValueError('number 使用两位数字字符串')
    for key, count in [('chapter', 7), ('kicker', 12), ('title', 14), ('lead', 15), ('punch', 15)]:
        if not short(d.get(key), count):
            raise ValueError(f'{key} 填入不超过 {count} 字的短句')
    for key, count in [('tracks', 2), ('tasks', 3)]:
        r = d.get(key)
        if not isinstance(r, list) or len(r) != count or (not all((short(x, 8) for x in r))):
            raise ValueError(f'{key} 请提供 {count} 项短文本，每项 1 到 8 字')
    e = d.get('envelope')
    if e is not None and (not (isinstance(e, list) and 32 <= len(e) <= 4096 and all((type(x) in (int, float) and 0 <= x <= 1 for x in e)))):
        raise ValueError('envelope 需为 32–4096 个 0 到 1 之间的数')


def beats(d):
    w = [min(6, max(3, len(s))) for s in d['tasks']]
    total = sum(w)
    start = 635
    for i, x in enumerate(w):
        width = 1080 * x / total
        yield (i, start + width / 2, width - 22, 5.3 + (start - 478) / 1210 * 3.88)
        start += width


@lru_cache(20)
def tile(n):
    bg = box(270, 384, 26, W)
    text(bg, n, 135, 192, 329, 900, K, 228)
    return bg


@lru_cache(24)
def shade(w, h, r, blur):
    m = Image.new('L', (w + blur * 6, h + blur * 6))
    m.paste(box(w, h, r, W).getchannel('A'), (blur * 3, blur * 3))
    return m.filter(ImageFilter.GaussianBlur(blur))


def sh(z, w, h, r, x, y, blur=15, a=0.2):
    if a <= 0.001:
        return
    mask = shade(round(w), round(h), round(r), blur)
    p = (round(x - mask.width / 2), round(y + blur * 0.68 - mask.height / 2))
    z.paste('#000000', p + (p[0] + mask.width, p[1] + mask.height), mask.point(lambda v: v * a))


def flip(z, x, y, n, u):
    old = tile(str(max(0, int(n) - 1)))
    new = tile(n)
    sh(z, 270, 384, 26, x + 8, y, 16, 0.7)
    top = (0, 0, 270, 192)
    bot = (0, 192, 270, 384)
    p = new.copy()
    p.paste(old.crop(bot), (0, 192))
    theta = math.pi * u
    height = round(192 * abs(math.cos(theta)))
    if height:
        front = old.crop(top) if u < 0.5 else new.crop(bot)
        front = ImageEnhance.Brightness(front).enhance(1 - 0.35 * math.sin(theta) ** 2)
        wid = 270 + round(15 * math.sin(theta))
        put(p, front.resize((wid, height), Image.Resampling.BICUBIC), 135, 192 + (-1 if u < 0.5 else 1) * height / 2)
    ImageDraw.Draw(p).line((0, 192, 269, 192), K, 3)
    put(z, p, x, y)


@lru_cache(32)
def chapter(n, name):
    label = glyph(name, 44, 850, W, 340)
    w = label.width + 134
    z = box(w, 94, 47, K)
    put(z, box(65, 65, 33, W), 49, 47)
    text(z, str(int(n)), 49, 47, 40, 890, K, 55)
    put(z, label, 98 + label.width / 2, 47)
    return z


def ink(s, size, weight, width, mix):
    p = glyph(s, size, weight, W, width)
    if mix == 0:
        return p
    return Image.blend(p, glyph(s, size, weight, V, width), mix)


def opening(z, t, d):
    b = E(t, 1.45, 2.03)
    if not b:
        for j, n in enumerate(d['number']):
            q = E(t, -0.09 + j * 0.116, 0.421 + j * 0.127)
            flip(z, 814 + 292 * j, 377 + (1 - q) * (42 + 24 * j), n, q)
        a = E(t, 0.2, 0.56)
        text(z, d['kicker'], 960, 666 + 28 * (1 - a), 53, 830, V, 920, a)
        a = E(t, 0.26, 0.72)
        title = glyph(d['title'], 147, 900, W, 1470)
        if a:
            put(z, title.crop((0, 0, title.width, max(1, round(title.height * a)))), 960, 808 + (1 - a) * title.height * 0.57)
        return
    tag = chapter(d['number'], d['chapter'])
    w = L(1920, tag.width, b)
    h = L(1080, 94, b)
    x = L(960, 69 + tag.width / 2, b)
    y = L(540, 98, b)
    clip = box(w, h, round(46 * b), K)
    if b < 0.81:
        for j, n in enumerate(d['number']):
            f = tile(n).copy()
            ImageDraw.Draw(f).line((0, 192, 269, 192), K, 3)
            scale = L(1, 0.17, b)
            small = f.resize((max(1, round(270 * scale)), max(1, round(384 * scale))), 1)
            put(clip, small, clip.width / 2 + (j - 0.5) * 292 * scale, clip.height / 2 - 163 * (1 - E(b, 0, 0.49)), 1 - E(b, 0.47, 0.81))
        for s, yy, sz, c in [(d['kicker'], 126, 53, V), (d['title'], 268, 147, W)]:
            put(clip, glyph(s, sz, 900, c, 1470), clip.width / 2, clip.height / 2 + yy * (1 - b), 1 - E(b, 0, 0.29))
    put(clip, tag, clip.width / 2, clip.height / 2, E(b, 0.67, 0.97))
    put(z, clip, x, y)


def tracks(z, t, d):
    u = E(t, 1.89, 2.42)
    split = E(t, 4.93, 5.52)
    w = L(42, 1598, u)
    h = L(42, 220, u)
    x = 960
    w = L(w, 112, split)
    h = L(h, 151, split)
    x = L(960, 528, split)
    y = L(508, 368, split)
    if t < 5.52:
        if u >= 1 and split == 0:
            sh(z, w, h, h / 2, x, y, 16, 0.12)
        band = box(w, h, L(h / 2, 24, split), K)
        put(z, band, x, y, u ** 0.35 * (1 - E(t, 5.43, 5.52)))
        weights = [max(3, min(6, len(s))) for s in d['tasks']]
        extent = sum(weights) + 1.55
        left = 960 - 710
        for i, s in enumerate(d['tasks']):
            start = [2.09, 2.79, 3.64][i]
            a = E(t, start, start + 0.38)
            off = E(t, 4.55 + i * 0.09, 4.91 + i * 0.09)
            cell = 1420 * weights[i] / extent
            if a and off < 1:
                q = E(t, start + 0.1, start + 0.29) * (1 - E(t, start + 0.73, start + 0.97) if i != 2 else 1)
                p = ink(s, 119, 900, round(cell), q)
                put(z, p, left + cell / 2, 508 + 40 * (1 - a) - 38 * off, a * (1 - off))
                if i < 2:
                    text(z, '、', left + cell + 42, 538, 110, 900, W, 104, E(t, start + 0.39, start + 0.56) * (1 - off))
            left += cell + 0.775 * 1420 / extent
    if not split:
        return
    for i, s in enumerate(d['tracks']):
        a = E(t, 4.92 + 0.11 * i, 5.49 + 0.11 * i)
        text(z, s, 237 - 52 * (1 - a), 368 + 246 * i, 72, 880, K, 358, a)
    progress = clamp((t - 5.3) / 3.88)
    head = 478 + 1210 * progress
    if t > 5.29:
        end = max(head, 583)
        sw = round(end - 472)
        if progress == 1:
            sh(z, sw, 151, 24, 472 + sw / 2, 368, 14, 0.12)
        wave = box(sw, 151, 24, K)
        pen = ImageDraw.Draw(wave)
        env = d.get('envelope')
        for j in range(52):
            x = 32 + 22.6 * j
            if x > sw - 7:
                break
            amp = env[round(j / 51 * (len(env) - 1))] if env else 0.14 + 0.85 * abs(math.sin(j * 0.631 + 1.35)) ** 0.78 * (0.49 + 0.51 * abs(math.sin(1.723 * j + 0.12)))
            a = E(sw - x, 6, 44)
            size = (8 + amp * 50) * a
            if a:
                pen.rounded_rectangle((x - 5, 75 - size, x + 5, 75 + size), 5, W)
        put(z, wave, 472 + sw / 2, 368, E(t, 5.29, 5.48))
    a = E(t, 5.1, 5.47) * (1 - E(t, 9.17, 9.43))
    if a:
        put(z, box(6, 488 * a, 3, K), head, 491, a)
    for j, cx, cw, start in beats(d):
        a = E(t, start - 0.045, start + 0.41)
        if not a:
            continue
        r = E(t, start + 0.41, start + 0.7)
        offset = 72 * (1 - a) - 6 * math.sin(math.pi * a) + 5 * math.sin(r * math.pi)
        y = 616 + offset
        sh(z, cw, 144, 24, cx, y, 17, 0.145 * a)
        card = box(cw, 144, 24, W)
        pos = cw / 2
        text(card, d['tasks'][j], pos + 26 * r, 72, 54, 845, K, cw - 86)
        if r > 0:
            x = pos - 9 - glyph(d['tasks'][j], 54, 845, K, cw - 86).width / 2
            put(card, box(39, 39, 20, K), x, 72, r)
            ImageDraw.Draw(card).line([(x - 9, 71), (x - 2, 78), (x + 10, 65)], W, 4, joint='curve')
        put(z, card, cx, y, a)
    lead = glyph(d['lead'], 64, 875, K, 710)
    punch = glyph(d['punch'], 64, 875, P, 760)
    x = 1050 - (lead.width + punch.width) / 2
    for i, p in enumerate((lead, punch)):
        a = E(t, 8.21 + 0.65 * i, 8.66 + 0.65 * i)
        put(z, p, x + p.width / 2, 788 + 31 * (1 - a), a)
        x += p.width


def frame(t, d):
    z = Image.new('RGB', (1920, 1080), K if t <= 1.45 else W)
    if t < 2.03:
        opening(z, t, d)
    else:
        tag = chapter(d['number'], d['chapter'])
        sh(z, tag.width, 94, 47, 69 + tag.width / 2, 98, 12, 0.16)
        put(z, tag, 69 + tag.width / 2, 98)
    if t > 1.89:
        tracks(z, t, d)
    return z
