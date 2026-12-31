# Adapted from Onyx UI Cut 16.6.0, scripts/fred_compare.py.
# See this package's __init__.py for scope, attribution and changes.
from math import sin, cos, pi
from PIL import Image, ImageDraw, ImageOps
from .ink import follow, press
from .paint import glyph, text, box, put, smooth as E, lerp as L, clamp, drop
from .desk import sh, chapter
K = '#17171A'
V = '#D8C5FF'
W = '#FFFFFF'
BLUE = '#1535C6'
YELLOW = '#FFF068'


def validate(d):
    def label(v, limit):
        return isinstance(v, str) and v.isprintable() and v.strip() and len(v) <= limit
    lengths = dict(chapter=7, prompt=32, revision=32, brand=15, wordmark=10,
                   subhead=34, cta=9, detail=15, result=15)
    for key, limit in lengths.items():
        if not label(d.get(key), limit):
            raise ValueError(f'{key} 需为 1 至 {limit} 字的单行文本')
    for key, count in [('nav', 3), ('labels', 3), ('slots', 4), ('artists', 4)]:
        items = d.get(key)
        if not isinstance(items, list) or len(items) != count or not all(label(x, 10) for x in items):
            raise ValueError(f'{key} 需为 {count} 条 1 至 10 字的文本')
    if type(d.get('compare_only', False)) is not bool:
        raise ValueError('compare_only 应为布尔值')
    if 'images' in d:
        count = 3 if d.get('compare_only') else 4
        if not isinstance(d['images'], list) or len(d['images']) != count:
            raise ValueError(f'images 需要 {count} 张已核对的本地界面截图')


def left(z, s, x, y, size, width, c=K, wt=800, a=1):
    im = glyph(s, size, wt, c, width)
    put(z, im, x + im.width / 2, y, a)


def right(z, s, x, y, size, width, c=K, wt=800):
    im = glyph(s, size, wt, c, width)
    put(z, im, x - im.width / 2, y)


def tag(z, s, x, y, a=1, lav=False, w=450):
    label = glyph(s, 46, 850, V if lav else W, w)
    p = box(label.width + 66, 91, 46, K)
    put(p, label, p.width * 0.5, 45)
    put(z, p, x, y, a)


def wave(p, mode):
    pen = ImageDraw.Draw(p)
    if mode == 0:
        for j in range(54):
            amp = 22 + 134 * abs(sin(j * 0.233 - 0.7) * cos(j * 0.074)) + 0.35 * j
            x = 62 + j * 10
            pen.line((x, 443 - amp, x, 443 + amp), K, 5)
    if mode == 1:
        for j in range(78):
            theta = 2 * pi * j / 78
            r = 281 + 43 * sin(theta * 4 + 0.2) + 63 * cos(3 * theta - 1.3)
            a = theta + 0.335
            pen.line((1130 + 82 * cos(a), 446 + 82 * sin(a), 1130 + r * cos(theta), 446 + r * sin(theta)), YELLOW, 11)
        pen.ellipse((1049, 365, 1211, 527), YELLOW)
        pen.ellipse((1104, 420, 1156, 472), BLUE)
    if mode == 2:
        for j in range(77):
            q = j / 76
            rgb = (round(248 - 45 * q), round(104 + 98 * q), round(60 + 50 * q))
            pts = []
            for i in range(181):
                a = i * 2 * pi / 180
                r = 88 + 243 * q + 46 * sin(3 * a - 4 * q) + 20 * cos(5 * a + 4 * q)
                pts.append((1020 + r * cos(a), 404 + r * sin(a)))
            pen.line(pts, rgb, 2)


def base(i, d):
    bg = (W, BLUE, '#111114')[i]
    ink = (K, YELLOW, '#FF774E')[i]
    z = Image.new('RGB', (1440, 810), bg)
    pen = ImageDraw.Draw(z)
    left(z, d['brand'], 50, 55, 38, 400, ink, 890)
    for j, s in enumerate(d['nav']):
        text(z, s, 985 + j * 160, 55, 25, 650, ink, 136)
    pen.line((47, 104, 1393, 104), ink, 2)
    if i == 0:
        pen.line((630, 104, 630, 763), ink, 2)
        left(z, d['wordmark'], 49, 214, 152, 527, K, 900)
        left(z, d['subhead'], 56, 662, 34, 527, K, 680)
        left(z, d['nav'][1], 676, 188, 65, 675)
        for j, a in enumerate(d['artists']):
            y = 271 + j * 115
            pen.line((674, y, 1388, y), K, 2)
            left(z, d['slots'][j], 680, y + 57, 36, 157, K, 660)
            left(z, a, 919, y + 57, 44, 425, K, 770)
            pen.line((1356, y + 46, 1376, y + 46, 1376, y + 66), K, 3)
            pen.line((1357, y + 65, 1376, y + 46), K, 3)
        pen.line((49, 762, 1393, 762), ink, 2)
    elif i == 1:
        left(z, d['wordmark'], 36, 251, 244, 772, ink, 900)
        left(z, d['brand'], 52, 449, 133, 727, ink, 900)
    else:
        left(z, d['wordmark'], 54, 372, 165, 637, W, 900)
        left(z, d['subhead'], 63, 546, 33, 510, ink, 670)
    wave(z, i)
    return z


def page(i, d, t):
    if '_pages' in d:
        p = d['_pages'][i]
        if i == 1 and t > 9.43:
            p = p.copy()
            revision = d['_pages'][3]
            end = round(1440 * E(t, 9.43, 9.99))
            if end > 0:
                p.paste(revision.crop((0, 0, end, 810)), (0, 0))
        return p
    p = d['_art'][i]
    if i == 0:
        q = E(t, 3.12, 3.61) * (1 - E(t, 4, 4.62))
        if q > 0:
            p = p.copy()
            x = 674
            end = x + round(714 * q)
            if end > x:
                piece = p.crop((x, 388, end, 500))
                p.paste(ImageOps.colorize(piece.convert('L'), K, V), (x, 388))
    if i == 1:
        p = p.copy()
        q = E(t, 9.4, 9.97)
        left(p, d['subhead'], 58, 666 - 93 * q, 33, 755, YELLOW, 680)
        if q > 0:
            w = round(80 + 353 * q)
            cta = box(w, 98, 49, YELLOW)
            left(cta, d['cta'], 46, 48, 42, 268, BLUE, 880, E(q, 0.4, 0.94))
            if q > 0.72:
                pen = ImageDraw.Draw(cta)
                pen.line((w - 99, 49, w - 53, 49), BLUE, 5)
                pen.line((w - 75, 26, w - 52, 49, w - 75, 72), BLUE, 5)
            put(p, cta, 55 + w / 2, 689 + 22 * (1 - q), q)
    return p


def show(z, d, i, t, cx, cy, w, a=1, focus=0):
    if a < 0.01:
        return
    w = round(w)
    h = round(w * 0.5625)
    q = page(i, d, t)
    r = focus
    boxsrc = (612 * r, 265 * r, 1440, 810 - 79 * r)
    if r > 0:
        q = q.resize((w, h), Image.Resampling.BICUBIC, box=boxsrc)
    elif w != 1440:
        q = q.resize((w, h), Image.Resampling.LANCZOS)
    q = q.convert('RGBA')
    q.putalpha(box(w, h, 17, W).getchannel('A'))
    if w in (531, 841, 1430, 1360, 500):
        sh(z, w, h, 17, cx, cy, 21, 0.17 * a)
    else:
        drop(z, q, cx, cy, a, 15)
        return
    put(z, q, cx, cy, a)


def prompt(z, t, d, revision=False):
    if revision:
        a = E(t, 7.18, 7.76) * (1 - E(t, 8.78, 9.19))
        move = 1 - a
        sec = 8.69
        s = d['revision']
        s = s[:round(len(s) * clamp((t - 7.74) / 0.7))]
        y = 741 + move * 77
        w = 1320
    else:
        move = E(t, 0.72, 1.36)
        a = 1 - E(t, 2.19, 2.74)
        s = d['prompt']
        sec = 0.69
        w = 1456 - 273 * move
        y = 480 - 234 * move - 105 * (1 - a)
    if a <= 0:
        return
    h = 174
    sh(z, 1320 if revision else 1456, h, 87, 960, y, 20, 0.108 * a * (1 if revision else 1 - move))
    z0 = box(w, h, 87, W, '#DCDCE1', 3)
    p = glyph(s, 61 if revision else round(67 - 10 * move), 780, K, w - 302)
    put(z0, p, 75 + p.width / 2, 87)
    if t < sec and (int(t * 5) % 2 or not revision):
        put(z0, box(5, 68, 2, '#805ECC'), 84 + p.width, 87)
    x = round(w) - 95
    r = round(59 - 9 * press(t, sec))
    put(z0, box(2 * r, 2 * r, r, K), x, 87)
    pen = ImageDraw.Draw(z0)
    pen.line((x, 112, x, 62), W, 7)
    pen.line((x - 24, 86, x, 61, x + 24, 86), W, 7)
    put(z, z0, 960, y, a)
    follow(z, t, [(8.29, 1350, 853), (8.64, 1517, 747), (8.9, 1517, 747)] if revision else [(0.02, 1786, 718), (0.61, 1586, 488), (0.72, 1586, 488), (0.98, 1579, 402)], presses=(sec,), a=E(t, 8.25, 8.53) * (1 - E(t, 8.73, 8.91)) if revision else 1 - E(t, 0.73, 0.91), lift=65)


def frame(t, d):
    if d.get('compare_only') and t >= 6.88:
        z = Image.new('RGB', (1920, 1080), W)
        q = E(t, 6.88, 7.74)
        for i in (0, 2, 1):
            x = 375 + i * 585
            if i == 1:
                show(z, d, i, 6.88, x, L(525, 475, q), L(1430, 531, q))
            else:
                show(z, d, i, 6.88, L(x * 1.32 - 305, x, q), 475, 531, q)
            text(z, d['labels'][i], x, 697 + 30 * (1 - q), 45, 785, K, 487, q)
        tab = chapter('01', d['chapter'])
        put(z, tab, 62 + tab.width / 2, 66)
        return z
    z = Image.new('RGB', (1920, 1080), W)
    first = E(t, 2.23, 2.96)
    duet = E(t, 3.98, 4.85)
    second = E(t, 5.42, 6.19)
    back = E(t, 6.88, 7.59)
    end = E(t, 8.81, 9.53)
    x0 = 960 - 585

    def mini(i, returning):
        x = 375 + i * 585
        a = E(t, 0.92 + i * 0.139, 1.51 + i * 0.139) if not returning else back
        b = 1 - E(t, 2.24, 2.63) if not returning else 1 - E(t, 8.76, 9.31)
        y = 606 if not returning else 366
        show(z, d, i, t, L(960 if not returning else x * 1.32 - 305, x, a), y + (1 - a) * (141 if returning else -158), 531, a * b)
        text(z, d['labels'][i], x, y + 212, 45, 785, K, 487, a * b if not returning else 0)
    if t < 2.96:
        prompt(z, t, d)
    if t < 2.64:
        for j in (2, 1):
            mini(j, False)
    if t <= 2.23:
        mini(0, False)
    if 2.23 < t < 5.99:
        x = L(L(x0, 960, first), 513, duet)
        y = L(606, 525, first)
        w = L(L(531, 1430, first), 841, duet)
        focus = 0 if '_pages' in d else E(t, 2.94, 3.54) * (1 - E(t, 3.96, 4.66))
        show(z, d, 0, t, x - 710 * second, y, w, 1 - second, focus)
        a = E(t, 3.01, 3.46) * (1 - E(t, 3.91, 4.2))
        tag(z, d['detail'], 960, 89, a)
    if t > 6.87 and t < 9.32:
        for i in (0, 2):
            mini(i, True)
    if t > 4.03:
        x = L(1407 + 646 * (1 - duet), 960, second)
        y = 525 - 159 * back + 159 * end
        w = L(L(L(841, 1430, second), 531, back), 1430, end)
        show(z, d, 1, t, x, y, w, duet)
    for i, x in enumerate([513, 1407]):
        if 4.18 < t < 5.85:
            tag(z, d['labels'][i], x, 851 + 45 * (1 - duet), E(t, 4.45, 4.87) * (1 - E(t, 5.4, 5.7)), i == 1)
    follow(z, t, [(1.58, 1162, 723), (2.13, 443, 601), (2.3, 443, 601)], presses=(2.19,), a=E(t, 1.53, 1.81) * (1 - E(t, 2.26, 2.45)))
    follow(z, t, [(4.72, 1657, 803), (5.31, 1515, 534), (5.6, 1515, 534)], presses=(5.36,), a=E(t, 4.71, 5.05) * (1 - E(t, 5.44, 5.67)))
    if back > 0:
        a = E(t, 7.27, 7.58) * (1 - E(t, 8.8, 8.97))
        tag(z, d['labels'][1], 960, 566, a, True)
        follow(z, t, [(7.14, 1161, 532), (7.47, 981, 442), (7.63, 981, 442)], presses=(7.53,), a=E(t, 7.19, 7.47) * (1 - E(t, 7.61, 7.8)))
        prompt(z, t, d, True)
    if t > 9.95:
        a = E(t, 9.95, 10.37)
        tag(z, d['result'], 960, 84 + 17 * (1 - a), a, True)
    tag0 = chapter('01', d['chapter'])
    put(z, tag0, 62 + tag0.width / 2, 66)
    return z
