"""Desktop stand-ins for the Presto firmware modules (presto, jpegdec), drawn
with Pillow, so the real app code can be run and screenshotted on a Mac.

Fidelity notes: the Presto's "sans" font is a Hershey vector font; here it's
approximated with Helvetica stretched to Hershey's proportions (cap height
21 px and roughly 1.3x wider per unit of scale), so text lengths and "..."
truncation come out close to, but not exactly, what the device draws.
"""
import io
import os

from PIL import Image, ImageDraw, ImageFont

W = H = 480
FONT_PATH = "/System/Library/Fonts/Helvetica.ttc"
STRETCH = 1.3
_fonts = {}


def _font(scale):
    size = max(6, int(round(29.3 * scale)))
    if size not in _fonts:
        try:
            _fonts[size] = ImageFont.truetype(FONT_PATH, size)
        except OSError:
            _fonts[size] = ImageFont.load_default()
    return _fonts[size]


class Display:
    def __init__(self, layers=2):
        self.layers = [Image.new("RGB", (W, H), (0, 0, 0)) for _ in range(layers)]
        self.layer = 0
        self.pen = (255, 255, 255)
        self.thickness = 1
        self.clip = None

    # pens & state
    def create_pen(self, r, g, b):
        return (r, g, b)

    def set_pen(self, pen):
        self.pen = pen

    def set_layer(self, n):
        self.layer = n

    def set_font(self, name):
        pass

    def set_thickness(self, t):
        self.thickness = t

    def get_bounds(self):
        return W, H

    def set_clip(self, x, y, w, h):
        self.clip = (x, y, x + w, y + h)

    def remove_clip(self):
        self.clip = None

    @property
    def _draw(self):
        return ImageDraw.Draw(self.layers[self.layer])

    # shapes
    def clear(self):
        self.layers[self.layer].paste(self.pen, (0, 0, W, H))

    def rectangle(self, x, y, w, h):
        if w > 0 and h > 0:
            self._draw.rectangle((x, y, x + w - 1, y + h - 1), fill=self.pen)

    def circle(self, x, y, r):
        self._draw.ellipse((x - r, y - r, x + r, y + r), fill=self.pen)

    def triangle(self, x1, y1, x2, y2, x3, y3):
        self._draw.polygon([(x1, y1), (x2, y2), (x3, y3)], fill=self.pen)

    def polygon(self, points):
        self._draw.polygon([tuple(p) for p in points], fill=self.pen)

    def line(self, x1, y1, x2, y2, t=1):
        self._draw.line((x1, y1, x2, y2), fill=self.pen, width=t)

    # text: y is the vertical centre line, as with the Hershey fonts
    def measure_text(self, s, scale=1, spacing=1):
        if not s:
            return 0
        return int(_font(scale).getlength(s) * STRETCH)

    def text(self, s, x, y, wordwrap=-1, scale=1, angle=0, spacing=1):
        if not s:
            return
        f = _font(scale)
        w = int(f.getlength(s)) + 4
        hh = int(f.size * 1.6)
        mask = Image.new("L", (w, hh), 0)
        md = ImageDraw.Draw(mask)
        stroke = 1 if self.thickness >= 3 else 0
        md.text((0, int(f.size * 1.1)), s, font=f, fill=255, anchor="ls", stroke_width=stroke, stroke_fill=255)
        mask = mask.resize((int(w * STRETCH), hh))
        baseline = y + int(9 * scale)
        top = baseline - int(f.size * 1.1)
        self.layers[self.layer].paste(self.pen, (int(x), top), mask)


class Touch:
    def __init__(self):
        self.x = self.y = 0
        self.state = False

    def poll(self):
        pass


class Wifi:
    def isconnected(self):
        return True


class Presto:
    def __init__(self, ambient_light=False, full_res=True, layers=2):
        self.display = Display(layers)
        self.touch = Touch()
        self.wifi = Wifi()
        self.frames = 0
        self.leds = True
        self.backlight = 1.0

    def connect(self):
        pass

    def auto_ambient_leds(self, on):
        self.leds = on

    def set_led_rgb(self, i, r, g, b):
        pass

    def set_backlight(self, b):
        self.backlight = b

    def update(self):
        self.frames += 1

    def partial_update(self, x, y, w, h):
        self.partials = getattr(self, "partials", 0) + 1

    def frame(self):
        """Layers composited the way the Presto does: black on top = see-through."""
        base = self.display.layers[0].copy()
        for top in self.display.layers[1:]:
            # a pixel is only transparent if all three channels are 0
            r, g, b = top.split()
            from PIL import ImageChops
            m = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > 0 else 0)
            base.paste(top, (0, 0), m)
        return base

    def save(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.frame().save(path)


# ---- jpegdec ----

class _JpegModule:
    JPEG_SCALE_FULL = 0
    JPEG_SCALE_HALF = 1
    JPEG_SCALE_QUARTER = 2
    JPEG_SCALE_EIGHTH = 3

    class JPEG:
        def __init__(self, display):
            self.d = display
            self.img = None

        def open_RAM(self, data):
            self.img = Image.open(io.BytesIO(bytes(data))).convert("RGB")

        def get_width(self):
            return self.img.width

        def get_height(self):
            return self.img.height

        def decode(self, x, y, scale=0, dither=True):
            f = 1 << scale
            img = self.img.resize((self.img.width // f, self.img.height // f))
            d = self.d
            layer = d.layers[d.layer]
            if d.clip:
                cx0, cy0, cx1, cy1 = d.clip
                ix0, iy0 = max(cx0 - x, 0), max(cy0 - y, 0)
                ix1, iy1 = min(cx1 - x, img.width), min(cy1 - y, img.height)
                if ix1 <= ix0 or iy1 <= iy0:
                    return
                img = img.crop((ix0, iy0, ix1, iy1))
                x, y = x + ix0, y + iy0
            layer.paste(img, (int(x), int(y)))


jpegdec = _JpegModule()
