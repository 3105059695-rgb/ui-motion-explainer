# Adapted from Onyx UI Cut 16.6.0, scripts/fred_bill.py.
# See this package's __init__.py for scope, attribution and changes.
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFilter
import numpy as np
from .paint import glyph, text, put, lerp as L, smooth as E
from .ledger import fmt, project, at, mark, device
from .ink import interp
K, W = ('#111115', '#ffffff')
SIZE = (1920, 1080)


def validate(d):

    def label(s, n=16):
        return isinstance(s, str) and s.isprintable() and (s.strip() and len(s) <= n)
    if not isinstance(d, dict) or not label(d.get('title')) or (not label(d.get('year'), 12)):
        raise ValueError('title 和 year 需为单行短文本')
    if type(d.get('months', 12)) != int or not 1 <= d.get('months', 12) <= 120:
        raise ValueError('months 应为 1–120 的整数')
    g, r = (d.get('groups'), d.get('items'))
    if not (isinstance(g, list) and len(g) == 2 and all((label(s, 10) for s in g))):
        raise ValueError('groups 需要两个分类名')
    if not isinstance(r, list) or len(r) != 6:
        raise ValueError('items 需要六行，每组三行')
    for i, item in enumerate(r):
        if not isinstance(item, dict) or not label(item.get('name'), 24):
            raise ValueError(f'第 {i + 1} 行缺少有效名称')
        v = item.get('value')
        if type(v) != int or not 1 <= v <= 99999999:
            raise ValueError(f'第 {i + 1} 行金额应为 1–99999999 的整数')
        if 'motif' in item and (type(item['motif']) != int or item['motif'] not in range(8)):
            raise ValueError('motif 图案编号为 0–7，也可省略')


@lru_cache(2)
def _studio():
    y, x = np.ogrid[-1:1:1080j, -1:1:1920j]
    q = 10 + 24 * np.exp(-1.1 * (x + 0.5) ** 2 - 1.2 * (y + 0.6) ** 2)
    q += 127 * np.exp(-9 * (x + 0.88) ** 2 - 2.8 * (y - 0.36) ** 2)
    return Image.fromarray((q[:, :, None] + [0, 2, 6]).clip(0, 255).astype('uint8'))


def _dash(p, y):
    pen = ImageDraw.Draw(p)
    for x in range(69, 1360, 32):
        pen.line((x, y, x + 19, y), K, 5)


@lru_cache(3)
def _roll(title, year, items):
    y, x = np.ogrid[:2190, :1440]
    q = 229 - 10 * np.cos(x * 0.004) + np.random.default_rng(54).normal(0, 1.8, (2190, 1440))
    sheet = Image.fromarray((q[:, :, None] + [2, 2, 1] + (x / 1440)[:, :, None] * [-14, -5, 3]).clip(0, 255).astype('uint8'))
    pristine = sheet.crop((0, 1110, 1440, 2190))
    text(sheet, title, 720, 152, 131, 900, K, 1290)
    text(sheet, year, 720, 275, 68, 820)
    _dash(sheet, 366)
    for i, (name, v) in enumerate(items):
        at(sheet, name, 71, 453 + 150 * i, 75, 840, K, 700)
        at(sheet, fmt(v), 1368, 453 + 150 * i, 86, 440, K, 900, right=True)
    _dash(sheet, 1320)
    at(sheet, '合计', 71, 1440, 129, 390, K, 890)
    text(sheet, '¥' + fmt(sum((v for _, v in items))), 720, 1690, 295, 900, K, 1350)
    text(sheet, '合计支出  /  人民币', 720, 1953, 56, 740)
    return (sheet, pristine)


def _paper(t, sheet):
    face = E(t, 1.27, 2.8)
    u = min(1, t / 2.35)
    start = 1110 * (0.8 * u + 0.2 * E(u, 0, 1)) + (1 - u) * -10
    b = 1 - face
    src = [(0, start), (1440, start), (1440, start + 1080), (0, start + 1080)]
    dest = [(240 + 454 * b, 7 * b), (1680 + 206 * b, 94 * b), (1680 + 45 * b, 1080 + 128 * b), (240 - 451 * b, 1080 - 188 * b)]
    data = project(src, dest)
    result = sheet.transform(SIZE, Image.Transform.PERSPECTIVE, data, Image.Resampling.BILINEAR)
    mask = Image.new('L', SIZE)
    ImageDraw.Draw(mask).polygon(dest, 255)
    z = _studio().copy()
    small = mask.resize((320, 180), 2).filter(ImageFilter.GaussianBlur(6))
    z.paste('#050607', (-22, 41, 1898, 1121), small.resize(SIZE, 2))
    ht = round(147 * (1 - E(t, 1.36, 2.24)))
    if ht > 3:
        for x in range(0, 1920, 8):
            y = round(dest[3][1] + (dest[2][1] - dest[3][1]) * (x - dest[3][0]) / (dest[2][0] - dest[3][0]))
            if y - ht >= 1080:
                break
            a = max(0, y - ht)
            if a >= 1080:
                continue
            h = min(y, 1080) - a
            ramp = Image.new('L', (1, h))
            ramp.putdata([round(255 * (1 - 0.66 * (i / ht) ** 4)) for i in range(h)])
            result.paste((15, 16, 19), (x, a, x + 8, a + h), ramp.point(lambda v: 255 - v).resize((8, h)))
    z.paste(result, (0, 0), mask)
    return z


def _num(z, s, x, y, sz, limit, a=1, c=K, align=1):
    if a <= 0:
        return
    p = glyph(s, round(sz), 900, c, max(8, round(limit)))
    put(z, p, x - align * p.width / 2, y, a)


def _list(t, pristine, items, totals, groups):
    f = E(t, 2.8, 3.75)
    if f < 1:
        z = _studio().copy()
        mask = Image.new('L', SIZE)
        ImageDraw.Draw(mask).rectangle((240, 0, 1680, 1080), 255)
        shadow = mask.resize((320, 180), 2).filter(ImageFilter.GaussianBlur(6)).resize(SIZE, 2)
        z.paste('#050607', (-22, 41, 1898, 1121), shadow)
        z.paste(pristine, (240, 0))
        z = Image.blend(z, Image.new('RGB', SIZE, W), E(t, 2.8, 3.56))
    else:
        z = Image.new('RGB', SIZE, W)
    g = E(t, 6.14, 6.79)
    gx = E(t, 5.79, 6.23)
    gy = E(t, 6.57, 6.91)
    tight = gx - gy
    fade = 1 - E(t, 5.75, 6.3)
    for i, r in enumerate(items):
        j = i // 3
        h = E(t, 5.78 + 0.012 * i, 6.23 + 0.012 * i)
        slide = E(t, 6.09 + 0.021 * (i % 3), 6.8 + 0.021 * (i % 3))
        y = L(L(453 + 150 * i - 1110, 107 + 118 * i, f), 327 + i % 3 * 217, slide)
        if y < -68:
            continue
        left = L(L(311, 295, f), 222 + 914 * j, h)
        right = L(L(1608, 1749, f), 880 + 914 * j - 111 * j * tight, h)
        if 'motif' in r:
            put(z, device(r['motif'], round(L(84, 115, h))), left - L(90, 81, h), y, f)
        at(z, r['name'], left, y, round(L(L(75, 63, f), 50, h)), round(L(850, 400, h) - 88 * j * tight), K, 700)
        _num(z, fmt(r['value']), right, y, L(L(86, 76, f), 62, h), L(440, 245, h))
        if i < 5:
            x = L(147, 99 + j * 914, h)
            w = L(1624, 798, h)
            yy = y + L(59, 109, slide)
            c = interp(W, '#dfdfe3', f * (1 - h if i == 2 else 1 - h + slide))
            ImageDraw.Draw(z).line((x, yy, x + w, yy), c, 2)
        if i < 3:
            p = E(t, 4.02 + 0.45 * i, 4.36 + 0.45 * i) * fade
            if p:
                ImageDraw.Draw(z).line((141, y + 5, 141 + 1638 * p, y + 5 - 10 * p), K, 11)
    y = L(210, 766, f)
    pen = ImageDraw.Draw(z)
    if fade > 0:
        for x in range(69, 1360, 32):
            x = round(960 + (x - 720) * L(1, 1.25, f))
            pen.line((x, y, x + round(L(19, 41, f)), y), interp(W, K, fade), 5)
    spent = E(t, 5.07, 5.59)
    if spent < 1:
        at(z, '合计', L(311, 149, f), L(330, 852, f), round(L(129, 82, f)), 390, K, 890, 1 - spent)
    if spent:
        at(z, groups[1], 149 + 180 * gx, 852, 82, 390, K, 890, spent * (1 - gx))
        at(z, groups[1], 1013, 135 + 38 * (1 - gy), 64, 390, K, 890, gy)
    if f < 1:
        text(z, '合计支出  /  人民币', 960, 843 + 350 * f, 56, 740, a=1 - f)
    s = fmt(sum(totals) - spent * totals[0])
    p = glyph(('¥' if g < 0.5 else '') + s, round(L(L(295, 101, f), 85, g)), 900, K, round(L(1350, 390, f) - 214 * tight))
    x = L(L(960 + p.width / 2, 1754, f), 1891, gx) - 97 * gy
    y = L(L(580, 851, f), 135, g)
    if gy:
        at(z, groups[0], 99, 135 + 54 * (1 - gy), 64, 390, K, 890, gy)
        _num(z, fmt(totals[0]), 880, 135 + 54 * (1 - gy), 85, 390, gy)
        for left in (99, 1013):
            pen.line((left, 213, left + 782 * gy, 213), K, 6)
    mark(z, x - p.width - 12, y - 51, p.width + 24, 105, '#e2daf9', E(t, 6.88, 7.29))
    put(z, p, x - p.width / 2, y)
    return z


def monthly(total, months):
    q, r = divmod(total * 100, months)
    n = q + int(2 * r >= months)
    return (f'{n // 100:,}' + (f'.{n % 100:02}' if n % 100 else ''), bool(r))


def _reading(t, items, totals, groups, months):
    """Reflow the highlighted column heading into an equation on the original paper."""
    from .paint import box
    z = Image.new('RGB', SIZE, W)
    pen = ImageDraw.Draw(z)
    release = E(t, 7.56, 8.32)
    lift = E(t, 8.77, 9.43)
    a = 1 - E(t, 7.56, 8.04)
    if a:
        at(z, groups[0], 99 - 80 * (1 - a), 135, 64, 390, K, 890, a)
        _num(z, fmt(totals[0]), 880 - 80 * (1 - a), 135, 85, 390, a)
    for j in (0, 1):
        left = 99 + 914 * j
        u = E(t, 7.57 + 0.08 * j, 8.02 + 0.08 * j)
        if u < 1:
            pen.line((left, 213, left + 782 * (1 - u), 213), interp(K, W, u), 6)
        for k in range(3):
            fade = E(t, 7.45 + 0.05 * (2 - k) + 0.02 * j, 7.86 + 0.04 * (2 - k) + 0.02 * j)
            if fade == 1:
                continue
            row = items[3 * j + k]
            y = 327 + 217 * k + 64 * fade
            if 'motif' in row:
                put(z, device(row['motif'], 115), left + 42, y, 1 - fade)
            at(z, row['name'], left + 123, y, 50, 400, K, 700, 1 - fade)
            _num(z, fmt(row['value']), left + 781, y, 62, 245, 1 - fade)
            if k < 2:
                pen.line((left, y + 109, left + 798 * (1 - fade), y + 109), interp('#dfdfe3', W, fade), 2)
    title = glyph(groups[1], 64, 890, K, 390)
    cx = L(1013 + title.width * 0.5, 960, release)
    cy = 135 + release * 81 - lift * 58
    dark = E(t, 8.03, 8.3)
    if dark:
        put(z, box(title.width + 92, 114, 57, K), cx, cy, dark)
    put(z, title, cx, cy, 1 - dark)
    put(z, glyph(groups[1], 64, 890, W, 390), cx, cy, dark)
    annual = fmt(totals[1])
    div = E(t, 8.07, 8.65)
    size = round(85 + 89 * release - 84 * lift)
    first = glyph(annual, size, 900, K, round(390 + 508 * release - 274 * lift))
    unit = glyph('元', round(size * 0.58), 775, K)
    scale = round(size * 0.72)
    divisor = glyph('÷ ' + str(months) + ' 个月', scale, 780, K, round(526 - 151 * lift))
    gap = round(22 * release)
    width = first.width + unit.width + gap * 3 + divisor.width
    center = L(1794 - first.width / 2, 960, release) - div * (width - first.width) * 0.5
    y = 135 + 339 * release - 117 * lift
    xp = center - first.width / 2
    h = L(105, first.height + 38, release)
    mark(z, xp - 12, y - h * 0.5, first.width + 24, h, '#e2daf9', 1)
    put(z, first, center, y)
    right = xp + first.width + gap
    put(z, unit, right + unit.width / 2, y + size * 0.062, E(t, 7.95, 8.3))
    put(z, divisor, right + unit.width + gap * 2 + divisor.width / 2, y + size * 0.04 + 38 * (1 - div), E(t, 8.29, 8.64))
    if t > 8.91:
        s, approx = monthly(totals[1], months)
        p = glyph(s, 348, 900, K, 1130)
        unit = glyph('元 / 月', 98, 810, K, 301)
        prefix = glyph('约', 83, 740, K, 94) if approx else None
        pad = prefix.width + 32 if prefix else 0
        start = 960 - (p.width + unit.width + 31 + pad) / 2
        baseline = 690 + p.height * 0.5
        if prefix:
            put(z, prefix, start + prefix.width / 2, baseline - prefix.height / 2 - 8, E(t, 9.03, 9.36))
        start += pad
        mark(z, start - 13, baseline - 46, p.width + 29, 54, '#d9c9ff', E(t, 9.49, 10.04))
        occupied = np.flatnonzero(np.asarray(p.getchannel('A')).max(axis=0))
        runs = np.split(occupied, np.flatnonzero(np.diff(occupied) > 1) + 1)
        for i, span in enumerate(runs):
            if len(span) == 0:
                continue
            x0, x1 = (int(span[0]), int(span[-1]) + 1)
            dt = 0.165 * i / max(1, len(runs) - 1)
            rel = E(t, 8.91 + dt, 9.35 + dt)
            if not rel:
                continue
            q = p.crop((x0, 0, x1, p.height))
            put(z, q, round(start) + (x0 + x1) * 0.5, 690 + 88 * (1 - rel), rel)
        a = E(t, 9.16, 9.61)
        put(z, unit, start + p.width + 31 + unit.width / 2, baseline - unit.height / 2 - 7 + 52 * (1 - a), a)
    return z


def frame(t, d):
    rows = d['items']
    totals = [sum((r['value'] for r in rows[k:k + 3])) for k in (0, 3)]
    if t >= 7.45:
        return _reading(t, rows, totals, d['groups'], d.get('months', 12))
    sheet, pristine = _roll(d['title'], d['year'], tuple(((r['name'], r['value']) for r in rows)))
    if t < 2.8:
        return _paper(t, sheet)
    return _list(t, pristine, rows, totals, d['groups'])
