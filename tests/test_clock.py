"""Clock touch handling: drags and button presses push only small areas."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from pp.clock import ClockApp, PANEL_RECT, GAUGE_RECT, SLIDER_Y, SEG_Y  # noqa: E402
from pp.tz import Zone, utc_mktime  # noqa: E402


class Display:
    def __getattr__(self, name):
        return lambda *a, **k: None

    def create_pen(self, r, g, b):
        return (r, g, b)

    def measure_text(self, t, scale=1, spacing=1):
        return int(len(t) * 19 * scale)


class Touch:
    x = y = 0
    state = False

    def poll(self):
        pass


class Presto:
    def __init__(self):
        self.display = Display()
        self.touch = Touch()
        self.full = 0
        self.parts = []
        self.backlight = None

    def update(self):
        self.full += 1

    def partial_update(self, x, y, w, h):
        self.parts.append((x, y, w, h))

    def set_backlight(self, b):
        self.backlight = b


class ClockTouchTests(unittest.TestCase):
    def setUp(self):
        self.p = Presto()
        self.now = [utc_mktime(2027, 7, 3, 9, 9, 36)]
        self.app = ClockApp(self.p, Zone("GMT0BST,M3.5.0/1,M10.5.0"), lambda: self.now[0], None,
                            settings_file=os.devnull + "/none")
        self.app.step()

    def press(self, x, y):
        t = self.p.touch
        t.x, t.y, t.state = x, y, True
        self.app.step()

    def move(self, x, y):
        t = self.p.touch
        t.x, t.y = x, y
        self.app.step()

    def release(self):
        self.p.touch.state = False
        self.app.step()

    def counts(self):
        return self.p.full, len(self.p.parts)

    def test_slider_drag_only_pushes_the_sheet(self):
        self.press(240, 150)
        self.release()                        # opens the sheet: one full update
        full, _ = self.counts()
        self.press(120, SLIDER_Y)
        for x in range(130, 380, 10):
            self.move(x, SLIDER_Y)
            self.now[0] += 1                  # seconds tick by mid-drag
        self.assertEqual(self.p.full, full, "no full-screen pushes while dragging")
        self.assertTrue(self.p.parts and all(r == PANEL_RECT for r in self.p.parts))
        self.assertGreater(self.p.backlight, 0.9)
        self.release()
        self.app.step()
        self.assertEqual(self.p.full, full + 1, "the missed tick is drawn after release")

    def test_button_lights_up_on_touch(self):
        self.press(240, 150)
        self.release()
        parts = len(self.p.parts)
        self.press(180, SEG_Y)                  # finger down on "Digital"
        self.assertEqual(self.app.pressed, ("face", 1))
        self.assertEqual(len(self.p.parts), parts + 1)   # drawn before release
        self.assertEqual(self.app.settings["face"], "analog")
        self.release()
        self.assertEqual(self.app.settings["face"], "digital")
        self.assertIsNone(self.app.pressed)

    def test_gauge_drag_pushes_only_the_gauge(self):
        self.press(240, 400)
        self.move(240, 380)
        self.move(240, 360)                   # first move shows the gauge (full)
        full = self.p.full
        for y in range(340, 100, -20):
            self.move(240, y)
        self.assertEqual(self.p.full, full)
        self.assertTrue(all(r == GAUGE_RECT for r in self.p.parts))
        self.release()


if __name__ == "__main__":
    unittest.main()


class FakeVector:
    """Records what the clock asks PicoVector to draw."""
    ANTIALIAS_BEST = 16

    def __init__(self, ints_only=False):
        self.ints_only = ints_only
        self.drawn = []
        outer = self

        class Polygon:
            def __init__(self):
                self.pts = []

            def path(self, *pts):
                if outer.ints_only and any(not isinstance(v, int) for p in pts for v in p):
                    raise TypeError("can't convert float to int")
                self.pts = pts

            def circle(self, x, y, r):
                self.pts = ((x, y, r),)

        class PicoVector:
            def __init__(self, d):
                pass

            def set_transform(self, t):
                pass

            def set_antialiasing(self, aa):
                outer.aa = aa

            def draw(self, poly):
                outer.drawn.append(poly.pts)

        self.Polygon, self.PicoVector, self.Transform = Polygon, PicoVector, object


class SmoothDrawingTests(unittest.TestCase):
    def run_clock(self, vec, face="analog"):
        from pp import clock as mod
        old = mod.picovector
        mod.picovector = vec
        try:
            app = ClockApp(Presto(), Zone("UTC0"), lambda: utc_mktime(2027, 7, 3, 10, 9, 36), None,
                           settings_file=os.devnull + "/none", face=face)
            app.step()
        finally:
            mod.picovector = old
        return app

    def test_hands_and_digits_are_antialiased(self):
        for face in ("analog", "digital"):
            vec = FakeVector()
            app = self.run_clock(vec, face)
            self.assertIsNotNone(app.vec)
            self.assertEqual(vec.aa, FakeVector.ANTIALIAS_BEST)
            self.assertGreater(len(vec.drawn), 10, face)

    def test_firmware_that_wants_whole_numbers(self):
        vec = FakeVector(ints_only=True)
        app = self.run_clock(vec)
        self.assertTrue(app.int_points)
        self.assertTrue(vec.drawn)
