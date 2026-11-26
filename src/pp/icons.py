# Player icons drawn from plain shapes, so there are no image files to copy
# and they scale to any size. (cx, cy) is the icon's centre, s its size.
import math


def _quad(d, x1, y1, x2, y2, w):
    """A line w px thick as a filled polygon (works on every PicoGraphics)."""
    dx, dy = x2 - x1, y2 - y1
    n = math.sqrt(dx * dx + dy * dy) or 1
    ox, oy = -dy / n * w / 2, dx / n * w / 2
    d.polygon([(int(x1 + ox), int(y1 + oy)), (int(x2 + ox), int(y2 + oy)),
               (int(x2 - ox), int(y2 - oy)), (int(x1 - ox), int(y1 - oy))])


def play(d, cx, cy, s):
    h = s // 2
    d.triangle(cx - h * 2 // 3 + 2, cy - h, cx - h * 2 // 3 + 2, cy + h, cx + h, cy)


def pause(d, cx, cy, s):
    h = s // 2
    w = max(3, s // 4)
    d.rectangle(cx - h + 2, cy - h, w, s)
    d.rectangle(cx + h - 2 - w, cy - h, w, s)


def next_(d, cx, cy, s):
    h = s // 2
    d.triangle(cx - h, cy - h, cx - h, cy + h, cx + h // 2, cy)
    d.rectangle(cx + h // 2, cy - h, max(3, s // 7), s)


def prev(d, cx, cy, s):
    h = s // 2
    d.triangle(cx + h, cy - h, cx + h, cy + h, cx - h // 2, cy)
    d.rectangle(cx - h // 2 - max(3, s // 7), cy - h, max(3, s // 7), s)


def back(d, cx, cy, s):
    h = s // 2
    w = max(3, s // 6)
    _quad(d, cx + h // 3, cy - h, cx - h // 2, cy, w)
    _quad(d, cx - h // 2, cy, cx + h // 3, cy + h, w)
    d.circle(cx - h // 2, cy, w // 2)


def down(d, cx, cy, s):
    h = s // 2
    w = max(3, s // 6)
    _quad(d, cx - h, cy - h // 3, cx, cy + h // 2, w)
    _quad(d, cx, cy + h // 2, cx + h, cy - h // 3, w)
    d.circle(cx, cy + h // 2, w // 2)


def shuffle(d, cx, cy, s):
    h = s // 2
    w = max(2, s // 9)
    a = max(4, s // 4)
    _quad(d, cx - h, cy + h * 2 // 3, cx + h - a, cy - h * 2 // 3, w)
    _quad(d, cx - h, cy - h * 2 // 3, cx - h // 6, cy - h // 6, w)
    _quad(d, cx + h // 6, cy + h // 6, cx + h - a, cy + h * 2 // 3, w)
    for y in (cy - h * 2 // 3, cy + h * 2 // 3):
        d.triangle(cx + h - a, y - a // 2 - 1, cx + h - a, y + a // 2 + 1, cx + h, y)


def repeat(d, cx, cy, s, one=False):
    h = s // 2
    w = max(2, s // 9)
    a = max(4, s // 4)
    top, bot = cy - h * 2 // 3, cy + h * 2 // 3
    d.rectangle(cx - h, top - w // 2, s - a // 2, w)          # top bar
    d.rectangle(cx - h + a // 2, bot - w // 2, s - a // 2, w)  # bottom bar
    d.rectangle(cx - h, top - w // 2, w, (bot - top) // 2 + w)  # left post
    d.rectangle(cx + h - w, cy, w, (bot - top) // 2 + w // 2)  # right post
    d.triangle(cx + h - a // 2 - 1, top - a // 2 - 1, cx + h - a // 2 - 1, top + a // 2 + 1, cx + h + 2, top)
    d.triangle(cx - h + a // 2 + 1, bot - a // 2 - 1, cx - h + a // 2 + 1, bot + a // 2 + 1, cx - h - 2, bot)
    if one:
        d.rectangle(cx - 1, cy - h // 3, max(2, s // 10), h * 2 // 3)


def speaker(d, cx, cy, s):
    h = s // 2
    d.rectangle(cx - h, cy - h // 3, h // 2, h * 2 // 3)
    d.triangle(cx - h + h // 2 - 1, cy - h // 3, cx - h + h // 2 - 1, cy + h // 3, cx + 1, cy - h)
    d.triangle(cx + 1, cy - h, cx - h + h // 2 - 1, cy + h // 3, cx + 1, cy + h)


def minus(d, cx, cy, s):
    w = max(3, s // 6)
    d.rectangle(cx - s // 2, cy - w // 2, s, w)


def plus(d, cx, cy, s):
    w = max(3, s // 6)
    d.rectangle(cx - s // 2, cy - w // 2, s, w)
    d.rectangle(cx - w // 2, cy - s // 2, w, s)


def bulb(d, cx, cy, s, on=True):
    h = s // 2
    r = h * 2 // 3
    d.circle(cx, cy - h // 4, r)
    d.rectangle(cx - r // 2, cy + h // 3, r, h // 2)
    if on:
        w = max(2, s // 10)
        for ang in (-150, -110, -70, -30):
            t = ang * math.pi / 180
            x1, y1 = cx + math.cos(t) * (r + 4), cy - h // 4 + math.sin(t) * (r + 4)
            x2, y2 = cx + math.cos(t) * (r + 9), cy - h // 4 + math.sin(t) * (r + 9)
            _quad(d, x1, y1, x2, y2, w)


def device(d, cx, cy, s, kind, bg):
    """Rough device pictograms: speaker, phone, computer, TV."""
    h = s // 2
    kind = (kind or "").lower()
    if kind == "smartphone":
        d.rectangle(cx - h // 2, cy - h, h, s)
    elif kind in ("tv", "castvideo"):
        d.rectangle(cx - h, cy - h * 2 // 3, s, h * 4 // 3 - 4)
        d.rectangle(cx - h // 3, cy + h * 2 // 3, h * 2 // 3, 4)
    elif kind == "computer":
        d.rectangle(cx - h + 3, cy - h * 2 // 3, s - 6, h)
        d.rectangle(cx - h, cy + h // 3 + 2, s, 5)
    else:  # speaker, cast audio, everything else
        d.rectangle(cx - h * 2 // 3, cy - h, h * 4 // 3, s)
        d.set_pen(bg)
        d.circle(cx, cy + h // 4, h // 3)
        d.circle(cx, cy - h // 2, h // 6)
