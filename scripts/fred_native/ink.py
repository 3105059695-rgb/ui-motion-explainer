# Adapted from Onyx UI Cut 16.6.0, scripts/ink.py and ui_cut.py, assets/ink/theme.json.
# See this package's __init__.py for scope, attribution and changes.
from functools import lru_cache
import math

from PIL import Image, ImageColor, ImageDraw, ImageFilter

from .paint import box, put, smooth as ease, lerp as mix, clamp

# Three values from the original interaction theme.
TIME = {'press': 0.085, 'release': 0.18}
LILAC = '#D6C2FF'


@lru_cache(32)
def arrow(h):
    p = Image.new('RGBA', (192, 236))
    d = ImageDraw.Draw(p)
    shape = [(30, 23), (37, 183), (75, 145), (105, 210), (136, 194), (104, 132), (158, 130), (30, 23)]
    d.polygon(shape, fill='#151921')
    d.line(shape, fill='white', width=10, joint='curve')
    z = Image.new('RGBA', p.size)
    z.paste('#081023', (2, 9, p.width + 2, p.height + 9), p.getchannel('A').filter(ImageFilter.GaussianBlur(8)).point(lambda t: t * 0.46))
    z.alpha_composite(p)
    return z.resize((round(h * 192 / 236), h), 1)


def interp(a, b, k):
    return tuple((round(mix(u, v, clamp(k))) for u, v in zip(ImageColor.getrgb(a) if isinstance(a, str) else a, ImageColor.getrgb(b) if isinstance(b, str) else b)))


def press(t, at):
    return ease(t, at - 0.04, at + TIME['press'] * 0.52) * (1 - ease(t, at + 0.045, at + TIME['release']))


def arc(start, end, u, lift=68):
    k = ease(u, 0, 1)
    return (mix(start[0], end[0], k), mix(start[1], end[1], k) - lift * 4 * k * (1 - k))


def cursor(z, x, y, *, down=0, ring=None, a=1, size=64):
    if a <= 0:
        return
    if ring is not None and 0 < ring < 1:
        R = round(mix(9, 48, ease(ring, 0, 1)))
        put(z, box(R * 2, R * 2, R, '#00000000', LILAC, 5), x, y, a * (1 - ring))
    p = arrow(round(size * (1 - 0.15 * down)))
    put(z, p, x + p.width * 0.342, y + p.height * 0.406, a)


def follow(z, t, keys, *, presses=(), a=1, lift=38):
    """Triples of seconds and hotspot x,y. Stops are explicit. Repeated coordinates give a dwell."""
    x, y = keys[0][1:]
    for lo, hi in zip(keys, keys[1:]):
        if t < lo[0]:
            break
        if t >= hi[0]:
            x, y = hi[1:]
            continue
        x, y = arc(lo[1:], hi[1:], (t - lo[0]) / (hi[0] - lo[0]), min(lift, math.dist(lo[1:], hi[1:]) * 0.13))
        break
    click = min(presses, key=lambda at: abs(t - at), default=-100.0)
    cursor(z, x, y, down=press(t, click), ring=(t - click) / 0.28, a=a)
    return (x, y)
