# Adapted from Onyx UI Cut 16.6.0, scripts/fred_booking.py.
# See this package's __init__.py for scope, attribution and changes.
from datetime import datetime
from math import sin, cos, pi
from PIL import Image, ImageDraw
from .paint import box, put, text, glyph, lerp as L, smooth as E
from .ink import follow, press, interp
from .desk import sh, chapter
from .compare import tag, left, K, W, V, BLUE, YELLOW
GRAY = '#62636b'
HAIR = '#D7D7DE'
SCALE = 1430 / 1440


def validate(d):

    def short(s, n):
        return isinstance(s, str) and s.isprintable() and (s.strip() and len(s) <= n)
    if not isinstance(d, dict):
        raise ValueError('booking 字段请按导出分镜填写')
    for k, n in [('wordmark', 10), ('brand', 15), ('venue', 15), ('cta', 9), ('chapter', 7), ('result', 15)]:
        if not short(d[k], n):
            raise ValueError(k + ' 需为 1 到 ' + str(n) + ' 字的短句')
    for k in ('dates', 'times', 'nav'):
        if not isinstance(d[k], list) or len(d[k]) != 3 or (not all((short(s, 10) for s in d[k]))):
            raise ValueError(k + ' 需恰好三项单行文本')
    for key, fmt in [('dates', '%m.%d'), ('times', '%H:%M')]:
        for s in d[key]:
            if len(s) != 5:
                raise ValueError('dates 和 times 请按 09.19 和 18:30 填写')
            datetime.strptime('2000 ' + s, '%Y ' + fmt)
    if len(set(zip(d['dates'], d['times']))) != 3:
        raise ValueError('三场日期和时间需可区分')
    if type(d['pick']) != int or d['pick'] not in range(3):
        raise ValueError('pick 使用 0、1 或 2')
    if type(d['price']) != int or not 1 <= d['price'] <= 99999:
        raise ValueError('price 为 1 至 99999 整数元')


def burst(p, cx, cy, scale, turn):
    pen = ImageDraw.Draw(p)
    for j in range(78):
        theta = 2 * pi * j / 78
        radius = (281 + 43 * sin(theta * 4 + 0.2) + 63 * cos(3 * theta - 1.3)) * scale
        a = theta + 0.335 + turn
        pen.line((cx + 82 * scale * cos(a), cy + 82 * scale * sin(a), cx + radius * cos(theta + turn), cy + radius * sin(theta + turn)), YELLOW, round(11 * scale))
    for r, c in ((81, YELLOW), (26, BLUE)):
        pen.ellipse((cx - r * scale, cy - r * scale, cx + r * scale, cy + r * scale), c)


def fit(z, s, x, y, sz, width, c=K, weight=810, a=1, side=0):
    if a <= 0:
        return
    g = glyph(s, round(sz), weight, c, round(width))
    put(z, g, x + g.width * side * 0.5, y, a)


def poster(surface, t, d, u, k):
    width = round(1440 - 870 * u - 40 * k)
    p = Image.new('RGB', (width, 810), BLUE)
    b = E(t, 0.78, 1.34)
    take = E(t, 0.89, 1.82)
    at = 1 - b
    sub = d['dates'][0] + ' — ' + d['dates'][-1] + '    /    ' + d['venue']
    if at:
        left(p, d['brand'], 50, 55, 38, 400, YELLOW, 890, at)
        for j, s in enumerate(d['nav']):
            text(p, s, 985 + j * 160, 55, 25, 650, YELLOW, 136, at)
        ImageDraw.Draw(p).line((47, 104, 1393, 104), interp(BLUE, YELLOW, at), 2)
        left(p, sub, 58, 573, 33, 755, YELLOW, 680, at)
        dp = press(t, 0.75)
        cta = box(433, 98, 49, YELLOW)
        left(cta, d['cta'], 46, 48, 42, 268, BLUE, 880)
        pen = ImageDraw.Draw(cta)
        x = 381 + round(13 * E(t, 0.35, 0.69))
        pen.line((x - 47, 49, x, 49), BLUE, 5)
        pen.line((x - 23, 26, x, 49, x - 23, 72), BLUE, 5)
        if dp:
            cta = cta.resize((round(433 - 24 * dp), round(98 - 6 * dp)), 1)
        put(p, cta, 271.5, 689 + 2 * dp, at)
    move = E(t, 0.83, 1.41)
    surface_height = L(446, 636, move) - 13 * k
    burst(p, L(1130, 320, take) - 35 * k, surface_height, 1 - 0.25 * move - 0.14 * k, (take * 0.22 + k * 0.74) * pi)
    fit(p, d['wordmark'], 36, L(251, 134, u) + 95 * k, L(244, 159, u) - 13 * k, L(772, 493, u) - 38 * k, YELLOW, 900, 1, 1)
    fit(p, d['brand'], L(52, 44, u), L(449, 269, u) + 78 * k, L(133, 78, u) - 6 * k, L(727, 489, u) - 42 * k, YELLOW, 900, 1, 1)
    surface.paste(p, (0, 0))


def motion_number(p, x, y, value, fmt, q, a, right=False):
    area = Image.new('RGBA', (399, 104))
    for n in (1, 2):
        if n == 1 and q >= 1 or (n == 2 and q <= 0):
            continue
        fit(area, fmt(n * value), 399 if right else 200, 52 + (n - 1 - q) * 106, 69 if right else 54, 397 if right else 99, K, 890, 1, -1 if right else 0)
    put(p, area, x - 199.5 if right else x, y, a)


def form(p, t, d, k):
    pick = d['pick']
    unit = d['price']
    a = E(t, 1.62, 1.91)
    active = E(t, 2.96, 3.19)
    double = E(t, 4.61, 4.98)
    cost = E(t, 4.73, 5.16)
    settle = E(t, 7.13, 8.12)
    leave = 1 - E(t, 7, 7.54)
    if not a:
        return
    amount = lambda n: f'¥{n:,}'
    if leave:
        dy = 42 * (1 - a)
        fit(p, '选择场次', 638, 93 + dy, 58, 410, K, 880, a * leave, 1)
        fit(p, d['venue'], 1372, 95 + dy, 37, 335, GRAY, 620, a * leave, -1)
        for y in [319, 503]:
            ImageDraw.Draw(p).line((638, y, 1374, y), interp(W, HAIR, a * leave), 2)
        c = E(t, 1.68, 2.19) * leave
        fit(p, '票数', 640, 384 + 42 * (1 - c), 45, 386, K, 800, c, 1)
        fit(p, amount(unit) + ' / 张', 640, 453 + 42 * (1 - c), 31, 385, GRAY, 625, c, 1)
        for j, x in enumerate((1100, 1324)):
            u = press(t, 4.61) * j
            r = 46 - 6 * u
            col = K if j else interp(HAIR, K, double)
            z = box(r * 2, r * 2, r, col)
            a1 = ImageDraw.Draw(z)
            a1.line((r - 15, r, r + 15, r), W, 5)
            if j:
                a1.line((r, r - 15, r, r + 15), W, 5)
            put(p, z, x, 412 + 38 * (1 - c), c)
        s = E(t, 1.89, 2.35) * leave
        fit(p, '合计', 640, 579 + 23 * (1 - s), 44, 315, K, 820, s, 1)
        s = E(t, 1.96, 2.42) * leave
        down = press(t, 6.97)
        w = 736 - 23 * down
        h = 109 - 7 * down
        fill = interp('#E9E9EC', K, active)
        cta = box(w, h, h / 2, fill)
        text(cta, '预览票面', w * 0.5, h * 0.5, 48, 815, interp('#85858B', W, active), 440)
        put(p, cta, 1006, 698 + 27 * (1 - s) + 4 * down, s)
    for j in range(3):
        alpha = E(t, 1.635 + j * 0.095, 1.95 + j * 0.095)
        if not alpha:
            continue
        sel = pick == j
        x = 751 + 254 * j
        cy = 221 + (1 - alpha) * 37
        touch = press(t, 2.96) if sel else 0
        f = active if sel else 0
        edge = interp(HAIR, K, f)
        panel = box(226 - 13 * touch, 126 - 7 * touch, 15, interp(W, K, f), edge, 2)
        put(p, panel, x, cy, alpha * leave)
        for zz, s in enumerate([d['dates'][j], d['times'][j]]):
            shade = interp(K if zz == 0 else GRAY, W if zz == 0 else V, f)
            shift = settle if sel else 0
            fit(p, s, L(x, 832, shift), L(cy - 23 + 57 * zz, 330 + 127 * zz, shift), L(46 if not zz else 34, 120 if not zz else 76, shift), L(192, 414, shift), shade if t < 7.27 else K, 886 if not zz else 695, alpha if sel else alpha * leave)
    qty = E(t, 1.69, 2.22)
    if t < 7.1:
        motion_number(p, 1212, 412 + 38 * (1 - qty), 1, str, double, qty)
        s = E(t, 1.9, 2.33)
        motion_number(p, 1373, 578 + 26 * (1 - s), unit, amount, cost, s, True)
    else:
        into = E(t, 7.1, 8.27)
        drift = E(t, 7.45, 8.36)
        fit(p, '2', 1212 + 36 * into, 412 - 89 * into, 54 + 28 * into, 96, K, 890)
        fit(p, amount(2 * unit), 1373 + (1278 + glyph(amount(2 * unit), 61, 890, K, 251).width * 0.5 - 1373) * drift, 578 - 72 * drift, 69 - 8 * drift, 397 - 146 * drift, K, 890, 1, -1)
        fit(p, '张', 1314, 326, 39, 80, K, 770, drift)
    stamp = E(t, 7.75, 8.38)
    if not stamp:
        return
    fit(p, '入场时间', 832, 195, 35, 398, GRAY, 735, stamp)
    fit(p, '票数', 1278, 195, 35, 247, GRAY, 735, stamp)
    fit(p, '总价', 1278, 425, 35, 246, GRAY, 735, stamp)
    fit(p, d['venue'], 832, 588, 53, 454, K, 815, stamp)
    pen = ImageDraw.Draw(p)
    for y in (246, 665):
        pen.line((585, y, 585 + 486 * stamp, y), K, 2)
    seam = E(t, 7.96, 8.55)
    for y in range(112, round(112 + 584 * seam), 22):
        pen.line((1122, y, 1122, y + 11), '#94938F', 3)
    ink = E(t, 8.45, 8.97)
    fit(p, '样票', 1274, 601, 44, 196, BLUE, 890, ink)
    fit(p, '不可入场', 1274, 658, 31, 198, BLUE, 750, ink)


def frame(t, d):
    z = Image.new('RGB', (1920, 1080), W)
    u = E(t, 0.84, 1.83)
    k = E(t, 7.12, 8.24)
    bg = Image.new('RGB', (1440, 810), interp(W, '#F8F7F0', k))
    poster(bg, t, d, u, k)
    form(bg, t, d, k)
    dy = round(94 * k)
    bg = bg.crop((0, dy, 1440, 810 - dy))
    h = round(804 - 2 * dy * SCALE)
    card = bg.resize((1430, h), Image.Resampling.LANCZOS).convert('RGBA')
    r = round(17 - 8 * k)
    mask = box(1430, h, r, W).getchannel('A')
    if k:
        pen = ImageDraw.Draw(mask)
        radius = 31 * k
        for y in [0, h]:
            pen.ellipse((1114 - radius, y - radius, 1114 + radius, y + radius), 0)
    card.putalpha(mask)
    sh(z, 1430, h, r, 960, 525, 21, 0.17)
    put(z, card, 960, 525)
    a = 1 - E(t, 0.11, 0.53)
    if a:
        tag(z, d['result'], 960, 84 - 31 * (1 - a), a, True)
        top = chapter('01', d['chapter'])
        put(z, top, 62 + top.width / 2, 66 - 31 * (1 - a), a)
    X = 751 + 254 * d['pick']
    trail = [(0.03, 697, 752), (0.68, 356, 689), (0.96, 356, 689), (2.83, X + 40, 229), (3.36, X + 40, 229), (4.52, 1324, 412), (4.84, 1324, 412), (5.32, 1428, 470), (6.08, 1428, 470), (6.87, 1100, 702), (7.19, 1100, 702)]
    follow(z, t, [(s, 245 + x * SCALE, 123 + y * SCALE) for s, x, y in trail], presses=(0.75, 2.96, 4.61, 6.97), a=E(t, 0.025, 0.3) * (1 - E(t, 7.07, 7.36)), lift=79)
    return z
