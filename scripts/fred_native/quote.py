# Adapted from Onyx UI Cut 16.6.0, scripts/fred_quote.py.
# See this package's __init__.py for scope, attribution and changes.
from datetime import date, timedelta
from functools import lru_cache
from math import pi, sin
from PIL import Image, ImageDraw
from .paint import glyph, text, box, put, lerp as L, smooth as E
from .ink import follow, press, interp
W = '#FFFFFF'
K = '#17171B'
G = '#707078'
V = '#DDCEFF'
U = '#8258D7'
DAYS = '一二三四五六日'
NUM = ['', '一', '两', '三', '四', '五', '六', '七', '八', '九', '十', '十一', '十二']


def day_column(iso):
    if isinstance(iso, str) and len(iso) == 2 and iso[0] == '周' and iso[1] in DAYS:
        return None, DAYS.index(iso[1])
    try:
        day = date.fromisoformat(iso)
        if day.isoformat() != iso or not 1001 <= day.year <= 9998:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError('date 请填周一到周日或有依据的 YYYY-MM-DD 日期') from None
    return day, day.weekday()


def validate(d):
    if not isinstance(d, dict):
        raise ValueError('quote 需要对象')

    def check(v, n):
        return isinstance(v, str) and bool(v.strip()) and v.isprintable() and (len(v) <= n)
    for k, n in [('title', 17), ('intro', 30), ('subject', 12)]:
        if not check(d.get(k), n):
            raise ValueError(f'{k} 需要 1 至 {n} 个可打印字符')
    a = d.get('after')
    if not (isinstance(a, list) and len(a) == 2 and all((check(v, 31) for v in a))):
        raise ValueError('after 需要两句，每句 1 至 31 字')
    h = d.get('hour')
    if type(h) != int or not 1 <= h <= 21:
        raise ValueError('hour 请填 1 至 21 的整点')
    day_column(d.get('date'))


def line(z, s, x, y, size, weight, lim, ink=K, a=1):
    p = glyph(s, size, weight, ink, lim)
    put(z, p, x + p.width / 2, y, a)


def timeword(hour):
    word = '凌晨' if hour < 6 else '早上' if hour < 9 else '上午' if hour < 12 else '中午' if hour == 12 else '下午' if hour < 18 else '晚上'
    return word + NUM[(hour - 1) % 12 + 1] + '点'


@lru_cache(maxsize=48)
def layout(iso, h, subject):
    day, col = day_column(iso)
    week = [day + timedelta(days=j - col) for j in range(7)] if day else []
    words = ['周' + DAYS[col], timeword(h), subject]

    def run(size):
        return [glyph(s, size, 835, K, 1460).width for s in words]
    size = 112
    widths = run(size)
    if sum(widths) > 1460:
        size = max(55, int(112 * 1460 / sum(widths)))
        widths = run(size)
    w0, w1, w2 = widths
    x = 118
    x0 = x + w0 / 2
    x1 = x + w0 + 14 + w1 / 2
    dot = x + w0 + w1 + 19
    x2 = dot + size * 0.97 + w2 / 2
    return (day, week, col, words, (x0, x1, x2), widths, size, dot)


def draw_progress(z, x, y, xd, yd, c, w, p):
    if p <= 0:
        return
    ImageDraw.Draw(z).line((round(x), round(y), round(L(x, xd, p)), round(L(y, yd, p))), c, w)


def schedule(z, t, day, week, col, h):
    left = 250
    right = 1830
    u = E(t, 4.35, 5.23)
    narrow = L((right - left) / 7, 158, u)
    wide = right - left - 6 * narrow
    xs = [left + j * narrow + (wide - narrow if j > col else 0) for j in range(8)]
    cx = xs[col] + wide / 2
    scan = E(t, 4.46, 5.29)
    if scan:
        ImageDraw.Draw(z).rectangle((xs[col] + 1, 331, xs[col + 1] - 1, 331 + 564 * scan), '#FAF8FF')
    y0 = 331
    tick = E(t, 5.79, 6.42)
    if tick:
        bg = box((right - left) * tick, 184, 0, '#F3F0FA')
        put(z, bg, left + bg.width / 2, 613, 0.9 * (1 - E(t, 6.37, 7.25)))
    a = E(t, 3.53, 4.16)
    line(z, f'{day.year}年{day.month}月' if day else '日程', 87, 110 + 33 * (1 - a), 69, 865, 563, K, a)
    for k, y in enumerate([331, 519, 707, 895]):
        u0 = E(t, 3.62 + 0.082 * k, 4.62 + 0.073 * k)
        draw_progress(z, left, y, right, y, '#27272C' if k == 0 else '#DDDFE5', 4 if not k else 2, u0)
        if k != 1:
            text(z, f'{h + k - 1:02d}:00', 148, y, 43, 570, G, 177, E(t, 4.01 + 0.07 * k, 4.57 + 0.07 * k))
    for j, x in enumerate(xs):
        q = E(t, 3.82 + 0.07 * j, 4.57 + 0.07 * j)
        draw_progress(z, x, 333, x, 895, '#DFE0E6', 2, q)
        if j == 7:
            break
        center = (xs[j] + xs[j + 1]) / 2
        active = j == col
        a = E(t, 3.54 + 0.085 * j, 4.17 + 0.068 * j)
        if not active:
            text(z, '周' + DAYS[j], center, (199 if day else 245) + 32 * (1 - a), 35 if day else 44, 610, G, 128, a)
        if not day:
            if active:
                put(z, box(165, 85, 43, V), center, 245, E(t, 4.22, 4.54))
            continue
        date_s = str(week[j].day) if week[j].month == day.month else f'{week[j].month}/{week[j].day}'
        if active:
            q = E(t, 4.22, 4.54)
            put(z, box(85, 85, 43, K), center, 270, q)
        else:
            q = 0
        text(z, date_s, center, 270 + 32 * (1 - a), 55, 825 if active else 555, interp(K, W, q), 135, a)
    return (cx, wide)


def controls(z, t, cx):
    a = E(t, 7.24, 7.66)
    if not a:
        return
    b = E(t, 8.81, 9.28)
    pulse = press(t, 8.78)
    y = 107 + 26 * (1 - a) + pulse * 3
    bw = L(199, 242, b) - pulse * 13
    btn = box(bw, 95 - 6 * pulse, 49, interp(K, '#F1EBFF', b))
    text(btn, '添加' if b < 0.5 else '已添加', btn.width / 2 + 17 * b, btn.height / 2, 42, 800, W if b < 0.5 else K, 162, abs(2 * b - 1))
    if b > 0.5:
        p = (b - 0.5) * 2
        draw_progress(btn, 28, 47, 41, 61, K, 5, min(1, p * 2))
        draw_progress(btn, 41, 61, 66, 34, K, 5, max(0, p * 2 - 1))
    put(z, btn, 1822 - bw / 2, y, a)
    keys = [(7.44, cx + 100, 668), (8.12, 1467, 286), (8.64, 1739, 123), (8.83, 1739, 123), (9.47, 1834, 265)]
    follow(z, t, keys, presses=(8.78,), a=E(t, 7.44, 7.86) * (1 - E(t, 8.93, 9.35)))


def frame(t, d):
    h = d['hour']
    day, week, col, words, xs, widths, size, dot = layout(d['date'], h, d['subject'])
    z = Image.new('RGB', (1920, 1080), W)
    settle = E(t, 0, 0.52)
    y = 458 + 68 * (1 - settle)
    extract = E(t, 2.91, 3.74)
    if extract < 1:
        a = 1 - extract
        line(z, d['title'], 113, y - 317 - 171 * extract, 96, 835, 1658, K, a)
        line(z, d['intro'], 115, y - 150 - 91 * extract, 74, 500, 1658, K, a)
        for j, s in enumerate(d['after']):
            line(z, s, 114, y + 162 + j * 126 + 90 * extract, 70, 500, 1654, K, a)
        line(z, '，', dot, y + size * 0.34, round(size * 0.82), 740, 110, K, a)
        line(z, '。', xs[2] + widths[2] * 0.5 + 12 + E(t, 2.04, 2.47) * 45, y + size * 0.34, round(size * 0.8), 740, 103, K, a)
    cx, wide = schedule(z, t, day, week, col, h) if t > 3.48 else (960, 224)
    shift = E(t, 2.95, 3.63)
    up = E(t, 3.6, 4.44)
    day_x = L(xs[0] - 16 * shift, cx, up)
    day_y = L(y, 199 if day else 245, up) - sin(pi * up) * 89
    h0 = E(t, 0.66, 1.18)
    day_w = L(widths[0] + 22, 123, up)
    if h0:
        r = box(day_w * h0, L(size + 24, 60, up), round(4 + 26 * up), V)
        put(z, r, day_x - day_w / 2 + r.width / 2, day_y, 1 - E(t, 4.32, 4.72))
    text(z, words[0], day_x, day_y, round(L(size, 37 if day else 47, up)), 830, K, round(day_w - 10))
    settle_time = E(t, 4.95, 5.3)
    arrive = E(t, 5.17, 5.98)
    time_x = L(L(xs[1], 620, E(t, 3.57, 4.23)), 148, arrive)
    time_y = L(y, 519, arrive) - sin(pi * arrive) * 54
    tw = L(widths[1], 300, settle_time)
    tw = L(tw, 152, arrive)
    q = E(t, 1.26, 1.83)
    if 0 < q and arrive < 1:
        draw_progress(z, time_x - tw / 2, time_y + size * 0.61, time_x + tw / 2, time_y + size * 0.58, U, 9, q * (1 - E(t, 4.91, 5.25)))
    if t > 3.68 and arrive < 1:
        put(z, box(tw + 22, L(size + 21, 66, arrive), 11, W), time_x, time_y, 1 - E(t, 5.63, 5.98))
    if settle_time < 1:
        text(z, words[1], time_x, time_y - 69 * settle_time, size, 835, K, round(tw), 1 - E(settle_time, 0, 0.49))
    if settle_time:
        text(z, f'{h:02d}:00', time_x, time_y + 64 * (1 - settle_time), round(L(98, 45, arrive)), 840, K, round(tw + 19), E(settle_time, 0.45, 1))
    dock = E(t, 6.33, 7.29)
    lock = E(t, 8.82, 9.27)
    av = E(t, 6.02, 6.56) * (1 - dock)
    if av:
        put(z, box(wide - 18, 166, 18, '#EDE4FF', '#A37FEB', 3), cx, 613, av)
    tx = L(L(xs[2], 1335, extract), cx, dock)
    ty = L(y, 613, dock) + 18 * sin(pi * dock)
    dark = E(t, 2.04, 2.47)
    width = L(widths[2], min(1009, widths[2] + 103), dark)
    width = L(width, min(882, width), extract)
    width = L(width, wide - 18, dock)
    height = L(size + 49, 166, dock)
    if dark:
        put(z, box(width, height, L(height * 0.5, 18, dock), interp(K, V, lock)), tx, ty, dark)
    text(z, words[2], tx, ty - 24 * dock, round(L(size, 62, dock)), 860, interp(interp(K, W, dark), K, lock), round(width - L(6, 50, dark)))
    if dock:
        text(z, f'{h:02d}:00 开始', tx, ty + 45, 36, 640, interp(V, K, lock), 510, E(dock, 0.58, 0.96))
    controls(z, t, cx)
    return z
