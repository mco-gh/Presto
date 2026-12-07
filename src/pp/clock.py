# Presto Clock: a full-screen clock that sets itself from network time (NTP)
# and works out daylight saving on its own (see tz.py).
#
# Faces: Analog (tapered hands with a sweep of coral for seconds) and
# Digital (big slanted seven-segment numerals over faint "ghost" segments).
#
# Touch
#   drag up/down anywhere   brightness (a gauge shows while you drag)
#   swipe left/right        switch face
#   tap                     settings sheet: brightness slider,
#                           Analog/Digital, 12h/24h. Tap the face to close.
#
# Layer 0 holds what changes rarely (background, dial, ghost segments);
# layer 1 is redrawn every second (hands/numerals, date, overlays). Pure
# black on layer 1 is transparent.

import math

from pp import compat
from pp.compat import json, ticks_ms, ticks_diff, sleep_ms, report
from pp.gesture import Gesture
from pp.tz import gmtime

W = H = 480
CX = CY = 240

SETTINGS_FILE = "clock_settings.json"
SYNC_EVERY_MS = 6 * 3600 * 1000      # NTP resync; the RTC drifts a little
SYNC_RETRY_MS = 30 * 1000            # until the first sync works
SYNC_RETRY_LATER_MS = 10 * 60 * 1000
PANEL_MS = 6000
GAUGE_MS = 1500
MIN_BRIGHT = 0.03
SHEET_TOP = 300
SLIDER_Y = 350
SLIDER_X0, SLIDER_X1 = 96, 384
SEG_Y = 428
GAUGE_RECT = (410, 44, 44, 380)       # x, y, w, h of the brightness gauge
PANEL_RECT = (0, SHEET_TOP, W, H - SHEET_TOP)
# the background glow: few, unevenly spaced bands (closer near the centre,
# where the colour changes fastest) keep drawing it quick
GLOW_RADII = (340, 300, 265, 235, 210, 188, 168, 150, 133, 117, 102, 88, 75, 63,
              52, 42, 33, 25, 18, 12, 7)

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("Jan", "Feb", "March", "April", "May", "June", "July",
          "Aug", "Sept", "Oct", "Nov", "Dec")

# seven-segment digits: segments a b c d e f g
DIGITS = {
    "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc",
    "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg",
}


def _lerp(a, b, t):
    return int(a + (b - a) * t)


class ClockApp:
    def __init__(self, presto, zone, clock, sync=None, settings_file=SETTINGS_FILE, zone_label="",
                 h24=False, brightness=0.7, face="analog"):
        """clock() -> UTC seconds; sync() sets the clock from NTP (raises on failure)."""
        self.presto = presto
        self.d = presto.display
        self.touch = presto.touch
        self.zone = zone
        self.zone_label = zone_label
        self.clock = clock
        self.sync_fn = sync
        self.settings_file = settings_file

        d = self.d
        self.INK = d.create_pen(240, 242, 250)
        self.DIM = d.create_pen(140, 148, 172)
        self.FAINT = d.create_pen(26, 31, 48)
        self.TICK = d.create_pen(92, 102, 132)
        self.ACCENT = d.create_pen(255, 99, 72)
        self.SHADOW = d.create_pen(3, 4, 8)
        self.SHEET = d.create_pen(16, 19, 30)
        self.TRACK = d.create_pen(48, 54, 76)
        self.DARK = d.create_pen(12, 12, 18)
        self.CLEAR = d.create_pen(0, 0, 0)
        d.set_font("sans")

        self.settings = {"brightness": max(MIN_BRIGHT, min(1.0, float(brightness))),
                         "face": "digital" if face == "digital" else "analog", "h24": bool(h24)}
        self.load_settings()
        self.apply_brightness()

        self.gesture = Gesture()
        self.mode = None            # during a drag: "bright" | "slider" | "swipe"
        self.panel = False
        self.panel_at = 0
        self.gauge_until = 0
        self.dirty0 = True          # redraw layer 0 (background, dial)
        self.dirty1 = True          # redraw all of layer 1 and push the whole screen
        self.dirty_panel = False    # redraw/push just the settings sheet
        self.dirty_gauge = False    # redraw/push just the brightness gauge
        self.tick_due = False       # the second changed (waits while a finger is down)
        self.pressed = None         # segment under the finger: (group, index)
        self.last_sec = None
        self.synced = self.clock_looks_set()
        self.next_sync = 0
        self.sync_error = False
        self.save_due = 0

    # ------------------------------------------------------------ settings

    def load_settings(self):
        try:
            with open(self.settings_file) as f:
                saved = json.load(f)
            for k in self.settings:
                if k in saved:
                    self.settings[k] = saved[k]
        except (OSError, ValueError):
            pass

    def save_settings(self):
        # Kept in memory for now; see compat.CAN_WRITE_FLASH for why.
        if not compat.CAN_WRITE_FLASH:
            return
        try:
            with open(self.settings_file, "w") as f:
                json.dump(self.settings, f)
        except OSError:
            pass

    def set_brightness(self, b):
        b = max(MIN_BRIGHT, min(1.0, b))
        if abs(b - self.settings["brightness"]) >= 0.004:
            self.settings["brightness"] = b
            self.apply_brightness()     # instant: the backlight is the real feedback
            if self.panel:
                self.dirty_panel = True
            if self.gauge_until:
                self.dirty_gauge = True

    def apply_brightness(self):
        self.presto.set_backlight(self.settings["brightness"])

    # ------------------------------------------------------------ time

    def clock_looks_set(self):
        # an RTC that was never set starts in 2000/2021; NTP gives the real year
        return gmtime(self.clock())[0] >= 2025

    def maybe_sync(self, now):
        if not self.sync_fn or ticks_diff(now, self.next_sync) < 0:
            return
        try:
            self.sync_fn()
            self.synced = True
            self.sync_error = False
            self.next_sync = ticks_ms() + SYNC_EVERY_MS
        except Exception as e:       # no Wi-Fi, NTP timeout, DNS...
            print("ntp:", e)
            self.sync_error = True
            self.next_sync = ticks_ms() + (SYNC_RETRY_LATER_MS if self.synced else SYNC_RETRY_MS)
        self.last_sec = None         # redraw with the corrected time
        self.dirty1 = True

    # ------------------------------------------------------------ loop

    def run(self):
        while True:
            try:
                self.step()
            except Exception as e:   # keep the clock running; say what went wrong
                print("clock error:")
                report(e)
                self.dirty0 = self.dirty1 = True
                sleep_ms(500)

    def step(self):
        now = ticks_ms()
        self.touch.poll()
        for ev in self.gesture.update(bool(self.touch.state), self.touch.x, self.touch.y, now):
            self.handle(ev, now)

        if self.panel and ticks_diff(now, self.panel_at + PANEL_MS) >= 0 and not self.gesture.down:
            self.panel = False
            self.dirty1 = True
        if self.gauge_until and ticks_diff(now, self.gauge_until) >= 0 and not self.gesture.down:
            self.gauge_until = 0
            self.dirty1 = True
        if self.save_due and ticks_diff(now, self.save_due) >= 0:
            self.save_due = 0
            self.save_settings()

        sec = int(self.clock())
        if sec != self.last_sec:
            self.last_sec = sec
            self.tick_due = True

        # The once-a-second full redraw waits while a finger is down, so a
        # drag on the slider or gauge only ever pays for its own small area.
        if self.dirty0 or self.dirty1 or (self.tick_due and not self.gesture.down):
            self.render(sec)
        elif self.dirty_panel or self.dirty_gauge:
            self.render_parts()
        elif not self.gesture.down:
            self.maybe_sync(now)
            sleep_ms(10)

    # ------------------------------------------------------------ touch

    def handle(self, ev, now):
        kind = ev[0]
        g = self.gesture
        if kind == "press":
            self.mode = None
            if self.panel:
                self.panel_at = now
                if abs(ev[2] - SLIDER_Y) <= 30 and SLIDER_X0 - 30 <= ev[1] <= SLIDER_X1 + 30:
                    self.mode = "slider"
                    self.slide_to(ev[1])
                else:
                    seg = self.segment_at(ev[1], ev[2])
                    if seg:
                        self.pressed = seg      # light it up under the finger now
                        self.dirty_panel = True
        elif kind == "drag":
            if self.pressed:
                self.pressed = None
                self.dirty_panel = True
            if self.mode is None:
                dx, dy = g.x - g.x0, g.y - g.y0
                self.mode = "bright" if abs(dy) >= abs(dx) else "swipe"
            if self.mode == "slider":
                self.panel_at = now
                self.slide_to(g.x)
            elif self.mode == "bright":
                if not self.gauge_until:
                    self.dirty1 = True          # first appearance: full redraw once
                self.gauge_until = now + GAUGE_MS
                # a full-height drag goes from dim to full
                self.set_brightness(self.settings["brightness"] - ev[1] / 380.0)
        elif kind == "release":
            if self.mode == "swipe" and abs(ev[2]) > 80 and abs(ev[2]) > abs(ev[3]):
                self.toggle_face()
            if self.mode in ("slider", "bright"):
                self.save_due = now + 800
            if self.mode == "bright":
                self.gauge_until = now + GAUGE_MS
            self.mode = None
        elif kind == "tap":
            self.tap(ev[1], ev[2], now)
            if self.pressed:
                self.pressed = None
                self.dirty_panel = True

    def slide_to(self, x):
        f = (x - SLIDER_X0) / float(SLIDER_X1 - SLIDER_X0)
        self.set_brightness(MIN_BRIGHT + max(0.0, min(1.0, f)) * (1 - MIN_BRIGHT))

    @staticmethod
    def segment_at(x, y):
        if abs(y - SEG_Y) > 30:
            return None
        if 24 <= x < 234:
            return ("face", 0 if x < 129 else 1)
        if 246 <= x < 456:
            return ("h24", 0 if x < 351 else 1)
        return None

    def tap(self, x, y, now):
        if not self.panel:
            self.panel = True
            self.panel_at = now
            self.dirty1 = True
            return
        self.panel_at = now
        if y < SHEET_TOP:
            self.panel = False
            self.dirty1 = True
            return
        seg = self.segment_at(x, y)
        if seg and seg[0] == "face":
            if ("analog", "digital")[seg[1]] != self.settings["face"]:
                self.toggle_face()
        elif seg and seg[0] == "h24":
            if bool(seg[1]) != self.settings["h24"]:
                self.settings["h24"] = bool(seg[1])
                self.save_due = now + 300
                self.dirty1 = True       # the digits change
        elif abs(y - SLIDER_Y) <= 30:
            self.slide_to(x)
            self.save_due = now + 800
        self.dirty_panel = True

    def toggle_face(self):
        self.settings["face"] = "digital" if self.settings["face"] == "analog" else "analog"
        self.save_due = ticks_ms() + 300
        self.dirty0 = self.dirty1 = True

    # ------------------------------------------------------------ drawing

    def render(self, sec):
        d = self.d
        digital = self.settings["face"] == "digital"
        if self.dirty0:
            d.set_layer(0)
            self.draw_background()
            if digital:
                self.draw_digits("88", "88", ghost=True)
            else:
                self.draw_dial()
        d.set_layer(1)
        d.set_pen(self.CLEAR)
        d.clear()
        local, abbrev = self.zone.local(sec)
        if not self.synced:
            self.draw_unsynced(digital)
        elif digital:
            self.draw_digital(local, abbrev)
        else:
            self.draw_analog(local, abbrev)
        if self.gauge_until:
            self.draw_gauge()
        if self.panel:
            self.draw_panel()
        self.dirty0 = self.dirty1 = self.dirty_panel = self.dirty_gauge = False
        self.tick_due = False
        self.presto.update()

    def render_parts(self):
        """Redraw and push only the sheet and/or gauge. Both are opaque, so
        drawing over the old pixels is enough, and partial_update() copies just
        that rectangle to the screen instead of all 480x480."""
        d = self.d
        d.set_layer(1)
        if self.dirty_panel and self.panel:
            self.draw_panel()
            self.presto.partial_update(*PANEL_RECT)
        if self.dirty_gauge and self.gauge_until:
            self.draw_gauge()
            self.presto.partial_update(*GAUGE_RECT)
        self.dirty_panel = self.dirty_gauge = False

    def text_c(self, s, cx, y, scale, pen, thickness=2, max_w=0):
        d = self.d
        if max_w:
            w = d.measure_text(s, scale)
            if w > max_w:
                scale *= max_w / w
        d.set_pen(pen)
        d.set_thickness(thickness)
        d.text(s, int(cx - d.measure_text(s, scale) // 2), int(y), scale=scale)

    def spaced(self, s, cx, y, scale, pen, gap, thickness=2, max_w=0):
        """Letter-spaced caps, centred; shrunk to fit max_w if given."""
        d = self.d
        widths = [d.measure_text(ch, scale) for ch in s]
        total = sum(widths) + gap * (len(s) - 1)
        if max_w and total > max_w:
            scale *= max_w / total
            widths = [d.measure_text(ch, scale) for ch in s]
            total = sum(widths) + gap * (len(s) - 1)
        x = cx - total // 2
        d.set_pen(pen)
        d.set_thickness(thickness)
        for ch, w in zip(s, widths):
            d.text(ch, int(x), int(y), scale=scale)
            x += w + gap

    def draw_background(self):
        # a soft radial glow from deep navy to near-black
        d = self.d
        edge, mid = (5, 6, 11), (30, 36, 58)
        d.set_pen(d.create_pen(*edge))
        d.clear()
        for r in GLOW_RADII:
            t = 1 - r / 340.0
            t = t * t
            d.set_pen(d.create_pen(_lerp(edge[0], mid[0], t), _lerp(edge[1], mid[1], t), _lerp(edge[2], mid[2], t)))
            d.circle(CX, CY, r)

    def quad(self, x1, y1, x2, y2, w1, w2):
        """A tapered bar from (x1,y1) w1 wide to (x2,y2) w2 wide."""
        dx, dy = x2 - x1, y2 - y1
        n = math.sqrt(dx * dx + dy * dy) or 1
        px, py = -dy / n, dx / n
        self.d.polygon([
            (int(x1 + px * w1 / 2), int(y1 + py * w1 / 2)), (int(x2 + px * w2 / 2), int(y2 + py * w2 / 2)),
            (int(x2 - px * w2 / 2), int(y2 - py * w2 / 2)), (int(x1 - px * w1 / 2), int(y1 - py * w1 / 2)),
        ])

    # ---- analog ----

    def draw_dial(self):
        d = self.d
        for i in range(60):
            a = i * math.pi / 30
            s, c = math.sin(a), -math.cos(a)
            if i % 5:
                d.set_pen(self.TICK)
                d.circle(int(CX + s * 206), int(CY + c * 206), 2)
            else:
                d.set_pen(self.ACCENT if i == 0 else self.INK)
                self.quad(CX + s * 178, CY + c * 178, CX + s * 210, CY + c * 210, 7, 7)

    def hand(self, angle, length, tail, w_base, w_tip, pen, shadow=True):
        s, c = math.sin(angle), -math.cos(angle)
        x1, y1 = CX - s * tail, CY - c * tail
        x2, y2 = CX + s * length, CY + c * length
        d = self.d
        if shadow:
            d.set_pen(self.SHADOW)
            self.quad(x1 + 4, y1 + 5, x2 + 4, y2 + 5, w_base, w_tip)
        d.set_pen(pen)
        self.quad(x1, y1, x2, y2, w_base, w_tip)
        d.circle(int(x2), int(y2), max(1, int(w_tip // 2)))

    def draw_analog(self, t, abbrev):
        h, m, s = t[3], t[4], t[5]
        # date and zone inside the dial, under the centre
        self.spaced("%s %d" % (DAYS[t[6]][:3].upper(), t[2]), CX, CY + 92, 0.93, self.DIM, 9, 3)
        self.spaced(abbrev[:6], CX, CY - 92, 0.72, self.TICK, 9, 2)
        tau = 2 * math.pi
        self.hand(tau * ((h % 12) + m / 60.0 + s / 3600.0) / 12, 112, 18, 16, 9, self.INK)
        self.hand(tau * (m + s / 60.0) / 60, 172, 22, 11, 6, self.INK)
        sa = tau * s / 60
        self.hand(sa, 194, 44, 3, 3, self.ACCENT)
        ss, sc = math.sin(sa), -math.cos(sa)
        d = self.d
        d.set_pen(self.ACCENT)
        d.circle(int(CX - ss * 44), int(CY - sc * 44), 6)
        d.circle(CX, CY, 10)
        d.set_pen(self.DARK)
        d.circle(CX, CY, 4)

    # ---- digital ----

    def seg_points(self, x, y, w, h, t, seg):
        """Hexagonal segment polygon for a digit box at (x, y), slanted."""
        g = 3
        half = h // 2
        if seg in "agd":
            yc = {"a": y + t // 2, "g": y + half, "d": y + h - t // 2}[seg]
            x1, x2 = x + t // 2 + g, x + w - t // 2 - g
            pts = [(x1, yc), (x1 + t // 2, yc - t // 2), (x2 - t // 2, yc - t // 2),
                   (x2, yc), (x2 - t // 2, yc + t // 2), (x1 + t // 2, yc + t // 2)]
        else:
            xc = x + t // 2 if seg in "fe" else x + w - t // 2
            if seg in "fb":
                y1, y2 = y + t // 2 + g, y + half - g
            else:
                y1, y2 = y + half + g, y + h - t // 2 - g
            pts = [(xc, y1), (xc + t // 2, y1 + t // 2), (xc + t // 2, y2 - t // 2),
                   (xc, y2), (xc - t // 2, y2 - t // 2), (xc - t // 2, y1 + t // 2)]
        slant = 0.09
        mid = y + half
        return [(int(px + (mid - py) * slant), int(py)) for px, py in pts]

    DIGIT_W, DIGIT_H, SEG_T = 80, 168, 17
    TOP = 122

    def digit_xs(self):
        w, gap, colon = self.DIGIT_W, 16, 34
        total = 4 * w + 2 * gap + 2 * gap + colon
        x = (W - total) // 2
        return [x, x + w + gap, x + 2 * w + 3 * gap + colon, x + 3 * w + 4 * gap + colon], x + 2 * w + 2 * gap

    def draw_digits(self, hh, mm, ghost=False, pen=None):
        d = self.d
        xs, _ = self.digit_xs()
        d.set_pen(self.FAINT if ghost else pen)
        for x, ch in zip(xs, hh + mm):
            segs = "abcdefg" if ghost else DIGITS.get(ch, "")
            for seg in segs:
                d.polygon(self.seg_points(x, self.TOP, self.DIGIT_W, self.DIGIT_H, self.SEG_T, seg))

    def draw_digital(self, t, abbrev):
        h, m, s = t[3], t[4], t[5]
        suffix = ""
        if not self.settings["h24"]:
            suffix = "AM" if h < 12 else "PM"
            h = h % 12 or 12
        hh = ("%2d" % h) if not self.settings["h24"] else ("%02d" % h)
        self.draw_digits(hh, "%02d" % m, pen=self.INK)
        d = self.d
        _, cx0 = self.digit_xs()
        cx = cx0 + 17                # middle of the colon's slot
        d.set_pen(self.ACCENT if s % 2 == 0 else self.FAINT)
        for cy in (self.TOP + 52, self.TOP + self.DIGIT_H - 52):
            d.rectangle(cx - 7 + int((self.TOP + self.DIGIT_H // 2 - cy) * 0.09), cy - 7, 14, 14)
        if suffix:
            self.spaced(suffix, W - 52, self.TOP - 26, 0.5, self.DIM, 4)
        date = "%s %d %s" % (DAYS[t[6]], t[2], MONTHS[t[1] - 1])
        self.text_c(date, CX, 348, 1.2, self.INK, 3, W - 40)
        # seconds: a thin bar that fills over the minute
        x0, x1, y = 90, W - 90, 392
        d.set_pen(self.FAINT)
        d.rectangle(x0, y, x1 - x0, 4)
        d.set_pen(self.ACCENT)
        d.rectangle(x0, y, int((x1 - x0) * (s + 1) / 60.0), 4)
        label = abbrev if not self.zone_label else "%s  %s" % (self.zone_label[:16].strip(), abbrev)
        self.spaced(label.upper(), CX, 430, 0.68, self.TICK, 4, 2, W - 64)

    def draw_unsynced(self, digital):
        if digital:
            self.draw_digits("--", "--", pen=self.TICK)
            d = self.d
            xs, cx0 = self.digit_xs()
            d.set_pen(self.TICK)
            for x in xs:
                d.polygon(self.seg_points(x, self.TOP, self.DIGIT_W, self.DIGIT_H, self.SEG_T, "g"))
        msg = "Can't reach network time. Retrying..." if self.sync_error else "Setting the time..."
        self.text_c(msg, CX, 360 if digital else CY + 92, 0.6, self.DIM)

    # ---- overlays ----

    def draw_gauge(self):
        d = self.d
        b = self.settings["brightness"]
        x, y0, y1 = 432, 96, 384
        d.set_pen(self.SHEET)
        d.rectangle(*GAUGE_RECT)
        d.set_pen(self.TRACK)
        d.rectangle(x - 5, y0, 10, y1 - y0)
        d.set_pen(self.INK)
        fill = int((y1 - y0) * (b - MIN_BRIGHT) / (1 - MIN_BRIGHT))
        d.rectangle(x - 5, y1 - fill, 10, fill)
        self.sun(x, y0 - 28, 9)
        self.text_c("%d%%" % round(b * 100), x, y1 + 22, 0.42, self.DIM, 1)

    def sun(self, cx, cy, r):
        d = self.d
        d.set_pen(self.INK)
        d.circle(cx, cy, r)
        for i in range(8):
            a = i * math.pi / 4
            s, c = math.sin(a), math.cos(a)
            self.quad(cx + s * (r + 4), cy + c * (r + 4), cx + s * (r + 9), cy + c * (r + 9), 3, 3)

    def draw_panel(self):
        d = self.d
        d.set_pen(self.SHEET)
        d.rectangle(0, SHEET_TOP, W, H - SHEET_TOP)
        d.set_pen(self.TRACK)
        d.rectangle(W // 2 - 24, SHEET_TOP + 10, 48, 4)

        # brightness slider
        self.sun(52, SLIDER_Y, 8)
        b = self.settings["brightness"]
        kx = int(SLIDER_X0 + (SLIDER_X1 - SLIDER_X0) * (b - MIN_BRIGHT) / (1 - MIN_BRIGHT))
        d.set_pen(self.TRACK)
        d.rectangle(SLIDER_X0, SLIDER_Y - 3, SLIDER_X1 - SLIDER_X0, 6)
        d.set_pen(self.ACCENT)
        d.rectangle(SLIDER_X0, SLIDER_Y - 3, kx - SLIDER_X0, 6)
        d.set_pen(self.INK)
        d.circle(kx, SLIDER_Y, 13)
        self.text_c("%d%%" % round(b * 100), 430, SLIDER_Y, 0.55, self.INK)

        # two segmented controls
        self.segmented(24, SEG_Y, 210, ("Analog", "Digital"), 0 if self.settings["face"] == "analog" else 1,
                       self.pressed[1] if self.pressed and self.pressed[0] == "face" else None)
        self.segmented(246, SEG_Y, 210, ("12h", "24h"), 1 if self.settings["h24"] else 0,
                       self.pressed[1] if self.pressed and self.pressed[0] == "h24" else None)

    def segmented(self, x, cy, w, labels, active, pressed=None):
        d = self.d
        h = 46
        half = w // 2
        d.set_pen(self.TRACK)
        d.rectangle(x, cy - h // 2, w, h)
        if pressed is not None and pressed != active:
            d.set_pen(self.ACCENT)          # under the finger: lit before release
            d.rectangle(x + pressed * half + 3, cy - h // 2 + 3, half - 6, h - 6)
        d.set_pen(self.INK)
        d.rectangle(x + active * half + 3, cy - h // 2 + 3, half - 6, h - 6)
        for i, label in enumerate(labels):
            self.text_c(label, x + i * half + half // 2, cy, 0.6, self.DARK if i == active else self.INK)
