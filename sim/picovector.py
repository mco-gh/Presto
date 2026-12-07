"""Desktop stand-in for the Presto firmware's picovector module: just the parts
the clock uses (Polygon.path/circle, PicoVector.draw with antialiasing).

Like the device, it blends a shape's soft edges into whatever is already on
the current layer, so on the clock's top layer (cleared to see-through black)
edges fade towards black, exactly as they will on the Presto.
"""
from PIL import Image, ImageDraw

ANTIALIAS_NONE = 0
ANTIALIAS_FAST = 4
ANTIALIAS_BEST = 16
SS = 4                      # supersampling factor for the mask


class Transform:
    def reset(self):
        pass


class Polygon:
    def __init__(self):
        self.paths = []         # lists of (x, y)
        self.circles = []       # (x, y, r)

    def path(self, *pts):
        for p in pts:
            for v in p:
                if not isinstance(v, (int, float)):
                    raise TypeError("path points must be numbers")
        self.paths.append([(float(x), float(y)) for x, y in pts])

    def circle(self, x, y, r):
        self.circles.append((float(x), float(y), float(r)))


class PicoVector:
    def __init__(self, display):
        self.d = display
        self.aa = ANTIALIAS_NONE

    def set_transform(self, t):
        pass

    def set_antialiasing(self, aa):
        self.aa = aa

    def draw(self, poly):
        xs, ys = [], []
        for path in poly.paths:
            xs += [p[0] for p in path]
            ys += [p[1] for p in path]
        for x, y, r in poly.circles:
            xs += [x - r, x + r]
            ys += [y - r, y + r]
        if not xs:
            return
        x0, y0 = int(min(xs)) - 2, int(min(ys)) - 2
        x1, y1 = int(max(xs)) + 3, int(max(ys)) + 3
        k = SS if self.aa else 1
        mask = Image.new("L", ((x1 - x0) * k, (y1 - y0) * k), 0)
        md = ImageDraw.Draw(mask)
        for path in poly.paths:
            md.polygon([((x - x0) * k, (y - y0) * k) for x, y in path], fill=255)
        for x, y, r in poly.circles:
            md.ellipse(((x - r - x0) * k, (y - r - y0) * k, (x + r - x0) * k, (y + r - y0) * k), fill=255)
        if k > 1:
            mask = mask.resize((x1 - x0, y1 - y0), Image.BOX)   # area coverage, as on the device
        layer = self.d.layers[self.d.layer]
        layer.paste(self.d.pen, (x0, y0), mask)
