# Adapted from Onyx UI Cut 16.6.0, scripts/paint.py.
# See this package's __init__.py for scope, attribution and changes.
from functools import lru_cache
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

_FONT = Path(__file__).resolve().parents[2] / 'assets/modules/director/assets/studio/fonts/NotoSansSC.ttf'


@lru_cache(maxsize=24)
def font(size, weight):
    """Select a fixed weight of the bundled OFL variable font on every OS."""
    try:
        face = ImageFont.truetype(str(_FONT), max(1, round(size)))
        face.set_variation_by_axes([max(100, min(900, round(weight)))])
    except (OSError, AttributeError, ValueError) as exc:
        raise ValueError('请检查随包 NotoSansSC.ttf 和 Pillow 的可变字体支持') from exc
    return face


def clamp(q):
    return max(0.0, min(1.0, q))


def lerp(a, b, q):
    return a + (b - a) * q


def smooth(t, a, b):
    v = clamp((t - a) / (b - a)) if a != b else float(t >= a)
    return v * v * v * (10 + v * (-15 + v * 6))


def box(w, h, r, fill, stroke=None, b=1):
    w = max(1, round(w))
    h = max(1, round(h))
    z = Image.new('RGBA', (w, h))
    ImageDraw.Draw(z).rounded_rectangle((0, 0, w - 1, h - 1), round(min(w / 2, h / 2, r)), fill, stroke, b)
    return z


def put(im, p, x, y, a=1):
    if a <= 0:
        return
    if p.mode != 'RGBA':
        p = p.convert('RGBA')
    if a < 0.999:
        p = p.copy()
        p.putalpha(p.getchannel('A').point(lambda v: v * a))
    pos = (round(x - p.width / 2), round(y - p.height / 2))
    if im.mode == 'RGBA':
        im.alpha_composite(p, pos)
    else:
        im.paste(p, pos, p)


def drop(im, p, x, y, a=1, r=17):
    if a < 0.002:
        return
    m = p.getchannel('A')
    s = Image.new('L', ((p.width + 6 * r) // 3, (p.height + 6 * r) // 3))
    s.paste(m.resize((max(1, p.width // 3), max(1, p.height // 3)), Image.Resampling.BILINEAR), (r, r))
    s = s.filter(ImageFilter.GaussianBlur(0.41 * r)).resize((s.width * 3, s.height * 3))
    xx, yy = (round(x - s.width / 2), round(y - s.height / 2 + 10))
    im.paste('#17141D', (xx, yy, xx + s.width, yy + s.height), s.point(lambda v: 0.27 * a * v))
    put(im, p, x, y, a)


@lru_cache(maxsize=300)
def glyph(s, size, weight=700, color='#131316', limit=1350):
    s = str(s)
    f = font(size, weight)
    left, top, right, bot = f.getbbox(s, anchor='ls')
    if right - left > limit:
        return glyph(s, max(1, math.floor(size * limit / (right - left)) - 1), weight, color, limit) if size > 1 else Image.new('RGBA', (1, 1))
    p = Image.new('RGBA', (max(1, right - left + 4), max(1, bot - top + 4)))
    draw = ImageDraw.Draw(p)
    draw.text((2 - left, 2 - top), s, fill=color, font=f, anchor='ls')
    return p


def text(im, s, x, y, size=48, weight=700, c='#131316', limit=1350, a=1):
    put(im, glyph(s, size, weight, c, limit), x, y, a)
