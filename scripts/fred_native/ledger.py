# Adapted from Onyx UI Cut 16.6.0, scripts/flow_ledger.py.
# See this package's __init__.py for scope, attribution and changes.
from functools import lru_cache
from math import sin

import numpy as np
from PIL import Image, ImageDraw

from .paint import box, glyph, put

K = '#101014'
W = '#ffffff'


def at(z, s, x, y, size, width, c=K, b=740, a=1, right=False):
    g = glyph(s, size, b, c, width)
    put(z, g, x + (-1 if right else 1) * g.width / 2, y, a)
    return g.width


def fmt(number):
    return f'{round(number):,}'


@lru_cache(16)
def metal(w, h, tint, grain=1.5):
    y, x = np.ogrid[0:1:complex(h), 0:1:complex(w)]
    q = 10 * np.cos(3.4 * y) + 23 * np.exp(-((x - 0.13) / 0.27) ** 2) - 10 * x + 7 * np.sin(7 * x)
    rng = np.random.default_rng(725)
    q += rng.normal(0, grain, q.shape) + rng.normal(0, grain * 0.42, (h, 1))
    pix = np.empty((h, w, 4), 'uint8')
    for i, t in enumerate(tint):
        pix[:, :, i] = np.clip(q + t, 0, 255)
    pix[:, :, 3] = 255
    return Image.fromarray(pix)


@lru_cache(64)
def device(i, h):
    """Original desktop objects, painted at 2x and reusable without photos."""
    h = max(12, h)
    r = 2 * h
    w = round(0.74 * r)
    p = Image.new('RGBA', (w, r))
    ink = ImageDraw.Draw(p)
    chrome = metal(w, r, (175, 182, 193) if i % 2 else (37, 41, 49))
    p.paste(chrome, (0, 0), box(w, r, r * 0.12, W).getchannel('A'))
    ink.rounded_rectangle((0, 0, w - 1, r - 1), int(r * 0.12), outline='#89909d', width=max(1, r // 85))

    def rect(x, y, a, b, c, t=0.02):
        ink.rounded_rectangle((x * w, y * r, a * w, b * r), round(t * r), c)
    if i == 3:
        p = Image.new('RGBA', (r, r))
        ink = ImageDraw.Draw(p)
        for shift, c, th in [(0.035, '#757884', 0.102), (0.071, '#15181f', 0.063)]:
            ink.arc((r * 0.07, r * shift, r * 0.93, r * 1.05), 153, 387, c, max(1, int(r * th)))
        for x in (0.08, 0.67):
            ink.rounded_rectangle((r * x, r * 0.52, r * (x + 0.25), r * 0.947), round(r * 0.098), '#15171c', '#80848f', max(1, r // 73))
            ink.rounded_rectangle((r * (x + 0.076), r * 0.55, r * (x + 0.226), r * 0.916), round(r * 0.055), '#454a55')
        return p.resize((h, h), 1)
    if i == 4:
        p = Image.new('RGBA', (w, r))
        ink = ImageDraw.Draw(p)
        rect(0.462, 0.63, 0.538, 0.92, '#a0a4b6')
        rect(0.17, 0.9, 0.83, 0.96, '#505562')
        ink.arc((w * 0.105, r * 0.06, w * 0.895, r * 0.765), 0, 180, '#939aa3', max(1, r // 23))
        rect(0.21, 0.032, 0.79, 0.651, '#212530', 0.21)
        for j in range(9):
            rect(0.307, 0.12 + j * 0.046, 0.693, 0.137 + j * 0.046, '#a5abb2')
        rect(0.458, 0.565, 0.544, 0.595, '#eba578')
    elif i >= 5:
        p = Image.new('RGBA', (r, r))
        ink = ImageDraw.Draw(p)
        bg = ('#25212e', '#192327', '#2f2920')[i % 3]
        fg = ('#b7a0ff', '#98e0d4', '#f6b175')[i % 3]
        ink.rounded_rectangle((0, 0, r - 1, r - 1), round(r * 0.21), bg, '#8b8d96', max(1, r // 90))
        if i == 5:
            for j, v in enumerate((0.33, 0.51, 0.22, 0.66, 0.39, 0.25, 0.48)):
                x = r * (0.23 + 0.09 * j)
                ink.rounded_rectangle((x - r * 0.023, r * (0.5 - v * 0.5), x + r * 0.023, r * (0.5 + v * 0.5)), round(0.022 * r), fg)
        elif i == 6:
            for j in range(4):
                a = (0.16 + 0.087 * j) * r
                ink.ellipse((a, a, r - a, r - a), outline=fg, width=max(1, r // 26))
        else:
            for j in range(3):
                x = r * (0.27 + j * 0.23)
                ink.line((x, 0.18 * r, x, 0.82 * r), fg, max(1, r // 29))
                y = r * (0.4, 0.66, 0.33)[j]
                ink.rounded_rectangle((x - 0.069 * r, y - 0.054 * r, x + 0.069 * r, y + 0.054 * r), round(0.02 * r), fg)
        return p.resize((h, h), 1)
    elif i == 0:
        rect(0.08, 0.071, 0.92, 0.51, '#0b0c0e', 0.054)
        for j in range(17):
            dy = 0.072 * (1 + sin(j * 0.85) ** 2)
            rect(0.15 + 0.042 * j, 0.29 - dy, 0.17 + 0.042 * j, 0.29 + dy, '#d6f0bb')
        for x in [0.27, 0.73]:
            for scale, c in [(0.125, '#101116'), (0.098, '#b1b4bc'), (0.083, '#4d4d57')]:
                ink.ellipse((x * w - r * scale, (0.741 - scale) * r, x * w + r * scale, (0.741 + scale) * r), c)
            rect(x - 0.014, 0.651, x + 0.014, 0.705, W)
    elif i == 1:
        for yc, sc in [(0.24, 0.117), (0.64, 0.26)]:
            for fac, c in [(1, '#060609'), (0.92, '#32343b'), (0.73, '#13131a'), (0.41, '#494a53'), (0.35, '#18191d')]:
                radius = sc * fac * r
                ink.ellipse((0.5 * w - radius, yc * r - radius, 0.5 * w + radius, yc * r + radius), c)
    else:
        rect(0.13, 0.13, 0.59, 0.17, '#f18236')
        for j in range(5):
            rect(0.13, 0.64 + j * 0.052, 0.87, 0.665 + j * 0.052, '#111217')
        rect(0.73, 0.12, 0.86, 0.21, '#adb4bf')
    return p.resize((round(w * 0.5), h), 1)


def mark(z, x, y, w, h, c, f):
    if f <= 0:
        return
    right = x + w * f
    points = [(x, y + 1), (right - 3, y - 3), (right, y + h - 3), (x + 2, y + h)]
    ImageDraw.Draw(z).polygon(points, c)


def project(src, dst):
    mat = []
    out = []
    for (u, v), (x, y) in zip(src, dst):
        mat.extend(((x, y, 1, 0, 0, 0, -u * x, -u * y), (0, 0, 0, x, y, 1, -v * x, -v * y)))
        out.extend((u, v))
    return np.linalg.solve(np.array(mat), np.array(out))
