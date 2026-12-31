# Adapted from Onyx UI Cut 16.6.0, scripts/fred_cutline.py.
# See this package's __init__.py for scope, attribution and changes.
from math import sin, cos, pi
from PIL import Image, ImageDraw
from .paint import box, glyph, put, text, smooth as ease, lerp, clamp
from .ink import cursor, interp
from . import desk
K, W, V, P = (desk.K, desk.W, desk.V, desk.P)


def validate(d):

    def short(v, n):
        return isinstance(v, str) and v.strip() and v.isprintable() and (len(v) <= n)
    if not isinstance(d, dict) or not short(d.get('chapter'), 7):
        raise ValueError('chapter 填 1 到 7 字')
    parts = d.get('phrases')
    if not isinstance(parts, list) or len(parts) != 2 or (not all((short(x, 11) for x in parts))):
        raise ValueError('phrases 需为两段文字，每段 1 到 11 字')
    times = d.get('seconds')
    if not isinstance(times, list) or len(times) != 3:
        raise ValueError('seconds 填前句、停顿和后句的秒数')
    for v, (lo, hi) in zip(times, [(1, 4), (0.5, 2.5), (1, 4)]):
        if type(v) not in (int, float) or not lo <= v <= hi or abs(v * 10 - round(v * 10)) > 1e-08:
            raise ValueError(f'seconds 每项在 {lo} 到 {hi} 秒之间，精确至十分之一秒')


def _handoff(z, t, d):
    previous = d.get('_previous')
    if t < 0.6 and previous:
        source = desk.frame(11, previous)
        for i, (x, y, x1, y1) in enumerate(((0, 0, 640, 207), (0, 217, 400, 480), (0, 485, 440, 746), (442, 485, 950, 746), (950, 485, 1274, 746), (1274, 485, 1860, 746), (250, 746, 1892, 923))):
            u = ease(t, 0.03 * i, 0.38 + 0.03 * i)
            put(z, source.crop((x, y, x1, y1)), (x + x1) / 2, (y + y1) / 2 + u * (-22 if i == 0 else 36), 1 - u)
    tab = desk.chapter(f"{(int(previous['number']) + 1) % 100:02d}" if previous else '01', d['chapter'])
    alpha = ease(t, 0.27, 0.69)
    if alpha:
        desk.sh(z, tab.width, 94, 47, 69 + tab.width / 2, 98, 12, 0.16 * alpha)
        put(z, tab, 69 + tab.width / 2, 98 + 20 * (1 - alpha), alpha)
    return ease(t, 0.16, 1.13)


def _ruler(z, x, y, scale, count, a):
    if a <= 0:
        return
    for j in range(count + 1):
        xi = x + j * scale * 0.1
        major = j % 10 == 0
        h = 25 if major else 17 if j % 5 == 0 else 10
        put(z, box(3 if major else 2, h, 1, K if major else '#A0A0A8'), xi, y + h / 2, a)
        if major:
            text(z, str(j // 10) + 's', xi, y + 55, 31, 670, '#63636A', 100, a)


def _phrase(z, s, x, width, t, i, read):
    u = ease(t, 0.64 + 0.15 * i, 1.23 + 0.15 * i)
    if not u:
        return
    room = max(16, round(width - 26))
    g = glyph(s, 88, 870, K, room)
    if g.height < 42 and len(s) >= 5:
        mid = (len(s) + 1) // 2
        lines = [glyph(v, 58, 850, K, room) for v in [s[:mid], s[mid:]]]
        g = Image.new('RGBA', (max((v.width for v in lines)), sum((v.height for v in lines)) + 11))
        put(g, lines[0], g.width / 2, lines[0].height / 2)
        put(g, lines[1], g.width / 2, g.height - lines[1].height / 2)
    cy = 302 + 36 * (1 - u)
    if read > 0:
        w = round((g.width + 21) * read)
        if w > 0:
            put(z, box(w, g.height + 19, 3, '#E5D9FF'), x - g.width / 2 - 10 + w / 2, cy + 4)
    put(z, g, x, cy, u)


def _selection(t):
    return 0.79 * clamp((t - 2.34) / 1.36) + 0.21 * ease(t, 2.34, 3.7)


def _drag(z, t, l, r, y, g):
    q = _selection(t)
    enter = ease(t, 1.41, 2.23)
    proceed = ease(t, 3.91, 4.62)
    cx = lerp(lerp(l - 155, l, enter) + (r - l) * q, 1026, proceed)
    cy = lerp(y + 126 * (1 - enter) - 19 * sin(pi * enter) + 9 * sin(pi * q), 812, proceed) - 36 * sin(pi * proceed)
    u = ease(t, 2.42, 2.68) * (1 - ease(t, 4.79, 5.1))
    if u:
        g1 = glyph('剪掉停顿', 54, 805, W, 247)
        g2 = glyph(f'{q * g:.1f} 秒', 56, 870, V, 219)
        down = ease(t, 4.645, 4.76) * (1 - ease(t, 4.79, 4.95))
        b = box(504, 122, 62, K)
        put(b, g1, 155, 61)
        put(b, g2, 379, 61)
        if down:
            b = b.resize((round(504 - 20 * down), round(122 - 5 * down)), 1)
        put(z, b, 960, 810 + 27 * (1 - u), u)
    a = ease(t, 1.35, 1.65) * (1 - ease(t, 4.83, 5.06))
    drag = ease(t, 2.25, 2.33) * (1 - ease(t, 3.73, 3.85))
    down = ease(t, 4.67, 4.76) * (1 - ease(t, 4.79, 4.93))
    when = 2.33 if t < 4.12 else 4.76
    cursor(z, cx, cy, down=down + drag, ring=(t - when) / 0.28, a=a, size=81)


def _replay(z, t, t0, t1, q):
    a = ease(t, 5.42, 5.98)
    if not a:
        return
    y = 814 + 21 * (1 - a)
    p = glyph(f'{t0:.1f} 秒', 76, 845, '#626168', 360)
    n = glyph(f'{t1:.1f} 秒', 85, 890, K, 360)
    highlight = ease(t, 6.03, 6.44)
    text(z, '时长', 570, y, 64, 790, K, 164, a)
    put(z, p, 798, y, a)
    if q > 0:
        x = 798 - p.width * 0.5 - 12
        put(z, box((p.width + 24) * q, 6, 3, K), x + (p.width + 24) * q * 0.5, y, a)
    if a > 0:
        arrow = Image.new('RGBA', (144, 94))
        ImageDraw.Draw(arrow).line([(5, 47), (129, 47), (97, 16), (129, 47), (97, 78)], K, 8, joint='curve')
        put(z, arrow, 1037, y, a)
    if highlight:
        w = (n.width + 34) * highlight
        put(z, box(w, n.height + 21, 2, V), 1268 - (n.width + 34 - w) / 2, y + 2)
    put(z, n, 1268, y, a)


def frame(t, d):
    if t <= 0.016 and d.get('_previous'):
        return desk.frame(11, d['_previous'])
    z = Image.new('RGB', (1920, 1080), W)
    expand = _handoff(z, t, d)
    a, g, b = d['seconds']
    before = a + g + b
    scale = 1584 / before
    close = ease(t, 4.92, 5.61)
    x0 = 168 + scale * g * close / 2
    x1 = 1752 - scale * g * close / 2
    l = x0 + a * scale
    r = x1 - b * scale
    if r < l:
        r = l
    y = lerp(368, 518, expand)
    w = lerp(1216, x1 - x0 + 48, expand)
    h = lerp(151, 198, expand)
    cx = lerp(1080, 960, expand)
    if t < 1.3:
        desk.sh(z, 1216, 151, 24, cx, y, 14, 0.12 * (1 - expand))
    band = box(w, h, 24, K)
    pen = ImageDraw.Draw(band)
    n1 = max(12, min(40, round(52 * a / (a + b))))
    play = clamp((t - 6.22) / 4)
    head = x0 + play * (a + b) * scale
    env = (d.get('_previous') or {}).get('envelope')
    for j in range(52):
        orig = 32 + 22.6 * j
        target = a * scale * (j + 0.5) / n1 if j < n1 else r - x0 + b * scale * (j - n1 + 0.5) / (52 - n1)
        x = lerp(orig, 24 + target, expand)
        amp = env[round(j / 51 * (len(env) - 1))] if env else 0.14 + 0.85 * abs(sin(j * 0.631 + 1.35)) ** 0.78 * (0.49 + 0.51 * abs(sin(1.723 * j + 0.12)))
        amp2 = amp * (0.97 - 0.24 * cos(j * 1.82)) * (0.52 if j in [0, n1 - 1, n1, 51] else 1)
        ht = lerp(8 + amp * 50, 8 + amp2 * 65, expand)
        spacing = a * scale / n1 if j < n1 else b * scale / (52 - n1)
        dx = lerp(5, min(6.6, spacing * 0.285), expand)
        c = V if play > 0 and x - 24 < head - x0 else W
        pen.rounded_rectangle((x - dx, h / 2 - ht, x + dx, h / 2 + ht), round(dx), c)
    if expand * (r - l) > 8:
        p = lerp(32 + 22.6 * (n1 - 0.5), 24 + l - x0, expand)
        pen.rounded_rectangle((p + 4, h / 2 - 4, p + expand * (r - l) - 4, h / 2 + 4), 4, interp(K, '#A8A7AD', expand))
    put(z, band, cx, y)
    q = _selection(t)
    end = l + q * (r - l)
    s = ease(t, 2.29, 2.43) * (1 - ease(t, 5.45, 5.65))
    if s:
        m = round(end - l)
        if m > 0:
            sel = box(m, 198, 0, V)
            if m > 18:
                ImageDraw.Draw(sel).rounded_rectangle((8, 95, m - 8, 103), 4, K)
            put(z, sel, (l + end) / 2, y, s)
        for flag, x in enumerate([l, end]):
            if flag and end - l < 9:
                continue
            put(z, box(6, 229, 3, P), x, y, s)
            put(z, box(18, 18, 9, P), x, y + (-1 if flag else 1) * 117, s)
    _ruler(z, x0, 642, scale, round((before - g * close) * 10), ease(t, 0.7, 1.18))
    elapsed = play * (a + b)
    _phrase(z, d['phrases'][0], (x0 + l) / 2, l - x0, t, 0, clamp(elapsed / a))
    _phrase(z, d['phrases'][1], (x1 + r) / 2, x1 - r, t, 1, clamp((elapsed - a) / b))
    u = ease(t, 0.68, 1.14)
    if u:
        time = before - g * close
        timer = glyph(f'{time:.1f} 秒', 61, 860, K, 304)
        x = 1816 - timer.width / 2
        put(z, timer, x, 102, u)
        txt = glyph('总时长', 38, 680, '#63636A', 185)
        put(z, txt, 1787 - timer.width - txt.width / 2, 106, u)
    if t < 5.11:
        _drag(z, t, l, r, y, g)
    _replay(z, t, before, a + b, ease(t, 5.89, 6.18))
    u = ease(t, 5.91, 6.22) * (1 - ease(t, 10.27, 10.57))
    if u:
        put(z, box(6, 271 * u, 3, P), head, y, u)
        put(z, box(34, 20, 7, P), head, y - 135 * u, u)
    return z
