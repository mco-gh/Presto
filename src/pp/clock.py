# Presto Clock: a full-screen clock that sets itself from network time (NTP)
# and works out daylight saving on its own (see tz.py).
#
# Faces: Analog (tapered hands with a sweep of coral for seconds) and
# Digital (big slanted seven-segment numerals over faint "ghost" segments).
#
# Touch
#   drag up/down anywhere   brightness (a gauge shows while you drag)
#   swipe left/right        switch face
#   tap                     settings sheet: alarm on/off and time,
#                           brightness slider, Analog/Digital, 12h/24h.
#                           Tap the face to close.
#
# Alarm: a soft chime on the piezo that starts barely audible and slowly gets
# louder (see chime.py) while the screen brightens. Tap the clock or Snooze
# for 9 more minutes; Stop ends it. It gives up on its own after 15 minutes.
#
# Layer 0 holds what changes rarely (background, dial, ghost segments);
# layer 1 is redrawn every second (hands/numerals, date, overlays). Pure
# black on layer 1 is transparent.

import math

from pp import compat
from pp.chime import Chime
from pp.compat import json, ticks_ms, ticks_diff, sleep_ms, report
from pp import sd
from pp.gesture import Gesture
from pp.tz import gmtime, Zone
from pp.tzdetect import zone_label as label_for

try:                                 # the firmware's antialiased vector drawing
    import picovector
except ImportError:                  # desktop tests: plain PicoGraphics shapes
    picovector = None

W = H = 480
CX = CY = 240

SETTINGS_FILE = "clock_settings.json"
SYNC_EVERY_MS = 6 * 3600 * 1000      # NTP resync; the RTC drifts a little
SYNC_RETRY_MS = 30 * 1000            # until the first sync works
SYNC_RETRY_LATER_MS = 10 * 60 * 1000
LOCATE_EVERY_MS = 24 * 3600 * 1000   # check which time zone we're in daily...
LOCATE_RETRY_MS = 3600 * 1000        # ...or hourly after a failed lookup
PANEL_MS = 6000
GAUGE_MS = 1500
MIN_BRIGHT = 0.03
SHEET_TOP = 196
ALARM_Y = 246               # alarm switch and time
STEP_Y = 304                # Hr -, Hr +, Min -, Min +
SLIDER_Y = 364
SLIDER_X0, SLIDER_X1 = 96, 384
SEG_Y = 430
STEP_X0, STEP_W, STEP_GAP = 24, 102, 8
TEST_X, TEST_W = 176, 84    # the Test button, next to the alarm switch
REPEAT_FIRST_MS = 450       # hold a step button: it repeats after this...
REPEAT_MS = 110             # ...this often
SNOOZE_S = 9 * 60
SUNRISE_MS = 60 * 1000      # while ringing the screen brightens over this long...
SUNRISE_TO = 0.7            # ...up to this (never dimmer than you set it)
RING_TOP = 300
RING_BTN_Y = 412
GAUGE_RECT = (410, 44, 44, 380)       # x, y, w, h of the brightness gauge
PANEL_RECT = (0, SHEET_TOP, W, H - SHEET_TOP)
# the background glow: few, unevenly spaced bands (closer near the centre,
# where the colour changes fastest) keep drawing it quick
GLOW_EDGE, GLOW_MID = (5, 6, 11), (30, 36, 58)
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


def parse_hm(s):
    """"7:05" / "07:05" -> minutes after midnight; None if empty or bad."""
    try:
        h, m = str(s).strip().split(":")
        h, m = int(h), int(m)
    except (ValueError, TypeError):
        return None
    if 0 <= h < 24 and 0 <= m < 60:
        return h * 60 + m
    return None


def _lerp(a, b, t):
    return int(a + (b - a) * t)


class ClockApp:
    def __init__(self, presto, zone, clock, sync=None, settings_file=SETTINGS_FILE, zone_label="",
                 h24=False, brightness=0.7, face="analog", alarm=None, buzzer=None, can_save=None,
                 zone_name="", locate=None, tz_auto=True):
        """clock() -> UTC seconds; sync() sets the clock from NTP (raises on failure).
        alarm: "HH:MM" to start with the alarm on, else off (at 7:00).
        buzzer: the firmware's presto.Buzzer, or None for silence.
        can_save: whether settings_file may be written; default
        compat.CAN_WRITE_FLASH (True for a file on the SD card).
        zone_name: e.g. "Europe/London", the zone `zone` is for.
        locate() -> (zone name, POSIX rule) for where the Presto is now (see
        tzdetect.py); with tz_auto, the clock follows it to new time zones."""
        self.presto = presto
        self.d = presto.display
        self.touch = presto.touch
        self.zone = zone
        self.zone_name = zone_name
        self.zone_label = zone_label or label_for(zone_name)
        self.locate_fn = locate
        self.tz_auto = bool(tz_auto)
        self.next_locate = 0
        self.clock = clock
        self.sync_fn = sync
        self.settings_file = settings_file
        self.can_save = compat.CAN_WRITE_FLASH if can_save is None else can_save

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

        # Hands, hub and dial marks go through PicoVector, which antialiases
        # their edges; PicoGraphics' own polygons have stair-stepped edges.
        self.vec = None
        self.int_points = False      # set if this firmware's path() wants ints
        if picovector:
            try:
                self.vec = picovector.PicoVector(d)
                self.vec.set_transform(picovector.Transform())
                aa = getattr(picovector, "ANTIALIAS_BEST", None)
                if aa is None:
                    aa = getattr(picovector, "ANTIALIAS_X16")
                self.vec.set_antialiasing(aa)
            except Exception as e:
                print("picovector unavailable:", e)
                self.vec = None

        self.settings = {"brightness": max(MIN_BRIGHT, min(1.0, float(brightness))),
                         "face": "digital" if face == "digital" else "analog", "h24": bool(h24),
                         "alarm_on": False, "alarm": 7 * 60}
        mins = parse_hm(alarm)
        if mins is not None:
            self.settings["alarm_on"] = True
            self.settings["alarm"] = mins
        self.settings["tz"] = zone_name
        self.settings["tz_rule"] = zone.rule
        self.load_settings()
        self.saved = dict(self.settings)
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

        self.chime = Chime(buzzer)
        self.ringing = False
        self.ring_t0 = 0
        self.snooze_until = 0       # UTC seconds, while snoozed
        self.fired = None           # the (year, yday, h, m) the alarm last rang for
        self.repeat_at = 0
        self.lit = None             # backlight level set while ringing

    # ------------------------------------------------------------ settings

    def load_settings(self):
        """Saved settings win over the power-on ones from secrets.py. Each is
        checked, so a damaged file can't stop the clock."""
        if not self.settings_file:
            return
        try:
            text = sd.read_text(self.settings_file)
            saved = json.loads(text) if text else {}
        except ValueError:
            saved = {}
        s = self.settings
        try:
            if "brightness" in saved:
                s["brightness"] = max(MIN_BRIGHT, min(1.0, float(saved["brightness"])))
            if saved.get("face") in ("analog", "digital"):
                s["face"] = saved["face"]
            if "h24" in saved:
                s["h24"] = bool(saved["h24"])
            if "alarm_on" in saved:
                s["alarm_on"] = bool(saved["alarm_on"])
            if "alarm" in saved and 0 <= int(saved["alarm"]) < 24 * 60:
                s["alarm"] = int(saved["alarm"])
            # the zone found last time, so a restart is right before Wi-Fi is up
            if self.tz_auto and saved.get("tz_rule"):
                self.set_zone(str(saved.get("tz") or ""), str(saved["tz_rule"]))
        except (TypeError, ValueError):
            pass

    def save_settings(self):
        # Only where it's safe: the SD card, or flash on fixed firmware (see
        # compat.CAN_WRITE_FLASH). Otherwise changes last until a restart.
        if not (self.can_save and self.settings_file) or self.settings == self.saved:
            return
        try:
            sd.write_text(self.settings_file, json.dumps(self.settings))
            self.saved = dict(self.settings)
        except OSError as e:         # card pulled out, full, read-only...
            print("couldn't save settings:", e)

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
        # (not while the alarm sounds: a slow NTP call would hold a note on)
        if not self.sync_fn or self.ringing or ticks_diff(now, self.next_sync) < 0:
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

    def set_zone(self, name, rule):
        """Switch time zone. Raises ValueError for a rule that won't parse."""
        zone = Zone(rule)
        self.zone, self.zone_name = zone, name
        self.zone_label = label_for(name)
        self.settings["tz"], self.settings["tz_rule"] = name, rule

    def maybe_locate(self, now):
        """Daily: ask which time zone we're in, and switch if it's changed."""
        if (not self.locate_fn or not self.tz_auto or self.ringing or not self.synced
                or ticks_diff(now, self.next_locate) < 0):
            return
        try:
            name, rule = self.locate_fn()
            self.next_locate = ticks_ms() + LOCATE_EVERY_MS
        except Exception as e:       # offline, service down: keep the zone we have
            print("time zone lookup:", e)
            self.next_locate = ticks_ms() + LOCATE_RETRY_MS
            return
        if (name, rule) == (self.zone_name, self.zone.rule):
            return
        try:
            self.set_zone(name, rule)
        except ValueError as e:
            print("time zone %s: bad rule %r: %s" % (name, rule, e))
            return
        print("time zone is now", name, rule)
        self.save_due = ticks_ms() + 300
        self.last_sec = None
        self.dirty1 = True

    # ------------------------------------------------------------ alarm

    def check_alarm(self, sec, now):
        if not (self.synced and self.settings["alarm_on"]) or self.ringing:
            return
        if self.snooze_until:
            if sec >= self.snooze_until:
                self.snooze_until = 0
                self.start_ring(now)
            return
        t = self.zone.local(sec)[0]
        key = (t[0], t[7], t[3], t[4])
        if t[3] * 60 + t[4] == self.settings["alarm"] and key != self.fired:
            self.fired = key
            self.start_ring(now)

    def start_ring(self, now):
        self.ringing = True
        self.ring_t0 = now
        self.panel = False
        self.gauge_until = 0
        self.mode = None
        self.pressed = None
        self.lit = None
        self.chime.begin(now)
        self.dirty1 = True

    def end_ring(self, snooze):
        self.chime.stop()
        self.ringing = False
        self.pressed = None
        if snooze:
            self.snooze_until = int(self.clock()) + SNOOZE_S
        self.lit = None
        self.apply_brightness()
        self.dirty1 = True

    def sunrise(self, now):
        """Brighten the screen a little at a time while the alarm sounds."""
        b = self.settings["brightness"]
        if b >= SUNRISE_TO:
            return
        f = min(1.0, ticks_diff(now, self.ring_t0) / float(SUNRISE_MS))
        lit = b + (SUNRISE_TO - b) * f
        if self.lit is None or abs(lit - self.lit) >= 0.01:
            self.lit = lit
            self.presto.set_backlight(lit)

    def alarm_changed(self):
        """After the alarm is switched or moved: no stale snooze, and setting it
        to the current minute doesn't set it off straight away."""
        self.snooze_until = 0
        if self.last_sec is not None:
            t = self.zone.local(self.last_sec)[0]
            self.fired = (t[0], t[7], t[3], t[4])
        self.save_due = ticks_ms() + 800
        self.dirty_panel = True
        self.tick_due = True          # the badge on the face, at the next full draw

    def step_alarm(self, i):
        h, m = divmod(self.settings["alarm"], 60)
        if i < 2:
            h = (h + (-1, 1)[i]) % 24
        else:
            m = (m + (-5, 5)[i - 2]) % 60
        self.settings["alarm"] = h * 60 + m
        self.settings["alarm_on"] = True          # changing the time means you want it
        self.alarm_changed()

    def fmt_hm(self, mins):
        h, m = divmod(mins, 60)
        if self.settings["h24"]:
            return "%02d:%02d" % (h, m)
        return "%d:%02d %s" % (h % 12 or 12, m, "AM" if h < 12 else "PM")

    # ------------------------------------------------------------ loop

    def run(self):
        while True:
            try:
                self.step()
            except Exception as e:   # keep the clock running; say what went wrong
                print("clock error:")
                report(e)
                self.chime.silence()   # never leave a note stuck on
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

        if (self.mode == "step" and self.pressed and self.pressed[0] == "step"
                and self.gesture.down and ticks_diff(now, self.repeat_at) >= 0):
            self.step_alarm(self.pressed[1])     # held down: keep stepping
            self.repeat_at = now + REPEAT_MS

        sec = int(self.clock())
        if sec != self.last_sec:
            self.last_sec = sec
            self.tick_due = True
            self.check_alarm(sec, now)
        if self.ringing:
            if self.chime.update(now):
                self.sunrise(now)
            else:
                self.end_ring(snooze=False)      # gave up after a while
        elif self.chime.playing and not self.chime.update(now):
            self.dirty_panel = True              # the Test preview ended

        # The once-a-second full redraw waits while a finger is down, so a
        # drag on the slider or gauge only ever pays for its own small area.
        if self.dirty0 or self.dirty1 or (self.tick_due and not self.gesture.down):
            self.render(sec)
        elif self.dirty_panel or self.dirty_gauge:
            self.render_parts()
        elif not self.gesture.down:
            self.maybe_sync(now)
            self.maybe_locate(now)
            sleep_ms(10)

    # ------------------------------------------------------------ touch

    def handle(self, ev, now):
        kind = ev[0]
        g = self.gesture
        if self.ringing:
            self.handle_ring(ev)
            return
        if kind == "press":
            self.mode = None
            if self.panel:
                self.panel_at = now
                if abs(ev[2] - SLIDER_Y) <= 26 and SLIDER_X0 - 30 <= ev[1] <= SLIDER_X1 + 30:
                    self.mode = "slider"
                    self.slide_to(ev[1])
                else:
                    seg = self.segment_at(ev[1], ev[2])
                    if seg:
                        self.pressed = seg      # light it up under the finger now
                        self.dirty_panel = True
                    if seg and seg[0] == "step":
                        self.mode = "step"      # acts now, repeats while held
                        self.step_alarm(seg[1])
                        self.repeat_at = now + REPEAT_FIRST_MS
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

    def handle_ring(self, ev):
        """While the alarm sounds: Stop ends it. Any other touch (a tap, a
        long press, a sleepy swipe) snoozes."""
        kind = ev[0]
        if kind == "press":
            self.pressed = ("ring", 1 if self.ring_button_at(ev[1], ev[2]) == 1 else 0)
            self.dirty1 = True
        elif kind in ("tap", "long"):
            self.end_ring(snooze=self.ring_button_at(ev[1], ev[2]) != 1)
        elif kind == "release":
            self.end_ring(snooze=True)

    @staticmethod
    def ring_button_at(x, y):
        if abs(y - RING_BTN_Y) <= 40:
            if 24 <= x < 292:
                return 0
            if 308 <= x < 456:
                return 1
        return None

    @staticmethod
    def segment_at(x, y):
        if abs(y - ALARM_Y) <= 26 and x < 168:
            return ("alarm", 0)
        if abs(y - ALARM_Y) <= 26 and TEST_X <= x < TEST_X + TEST_W + 8:
            return ("test", 0)
        if abs(y - STEP_Y) <= 26 and STEP_X0 <= x < W - STEP_X0:
            return ("step", min(3, (x - STEP_X0) // (STEP_W + STEP_GAP)))
        if abs(y - SEG_Y) > 28:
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
        if seg and seg[0] == "alarm":
            self.settings["alarm_on"] = not self.settings["alarm_on"]
            self.alarm_changed()
        elif seg and seg[0] == "step":
            pass                         # already stepped when pressed
        elif seg and seg[0] == "test":
            if self.chime.playing:
                self.chime.stop()
            else:
                self.chime.preview(now)  # hear it now: start, middle and end loudness
        elif seg and seg[0] == "face":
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
        if self.synced:
            self.draw_badge()
        if self.ringing:
            self.draw_ring()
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
        if max_w:
            w = self.measure(s, scale)
            if w > max_w:
                scale *= max_w / w
        self.text_l(s, cx - self.measure(s, scale) // 2, y, scale, pen, thickness)

    # The built-in Hershey font draws ":" as two tiny strokes that look like
    # a small "x" at these sizes, so in text with a colon (times like 7:30)
    # it's drawn here as two round dots instead.

    @staticmethod
    def colon_w(scale):
        return 12 * scale

    def measure(self, s, scale):
        parts = s.split(":")
        w = sum(self.d.measure_text(p, scale) for p in parts if p)
        return int(w + self.colon_w(scale) * (len(parts) - 1))

    def text_l(self, s, x, y, scale, pen, thickness=2):
        """Left-aligned text (y is its vertical middle), with real colons."""
        d = self.d
        d.set_thickness(thickness)
        for i, part in enumerate(s.split(":")):
            if i:
                cw = self.colon_w(scale)
                r = max(1.5, scale * 1.6 + thickness * 0.4)
                d.set_pen(pen)
                for dy in (-5.5 * scale, 5.5 * scale):
                    self.dot(x + cw / 2, y + dy, r)
                x += cw
            if part:
                d.set_pen(pen)
                d.text(part, int(x), int(y), scale=scale)
                x += d.measure_text(part, scale)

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
        d.set_pen(d.create_pen(*GLOW_EDGE))
        d.clear()
        for r in GLOW_RADII:
            d.set_pen(self.glow_pen(r))
            d.circle(CX, CY, r)

    def glow_pen(self, r):
        """The background's colour at distance r from the centre."""
        t = max(0.0, 1 - r / 340.0)
        t = t * t
        e, m = GLOW_EDGE, GLOW_MID
        return self.d.create_pen(_lerp(e[0], m[0], t), _lerp(e[1], m[1], t), _lerp(e[2], m[2], t))

    def quad(self, x1, y1, x2, y2, w1, w2, smooth=True):
        """A tapered bar from (x1,y1) w1 wide to (x2,y2) w2 wide."""
        dx, dy = x2 - x1, y2 - y1
        n = math.sqrt(dx * dx + dy * dy) or 1
        px, py = -dy / n, dx / n
        self.shape([
            (x1 + px * w1 / 2, y1 + py * w1 / 2), (x2 + px * w2 / 2, y2 + py * w2 / 2),
            (x2 - px * w2 / 2, y2 - py * w2 / 2), (x1 - px * w1 / 2, y1 - py * w1 / 2),
        ], smooth)

    def shape(self, pts, smooth=True):
        """A filled polygon in the current pen: smooth-edged when PicoVector is
        there. Points may be fractional, which keeps thin hands even."""
        if self.vec and smooth:
            poly = picovector.Polygon()
            if not self.int_points:
                try:
                    poly.path(*pts)
                    self.vec.draw(poly)
                    return
                except TypeError:
                    self.int_points = True
                    poly = picovector.Polygon()
            poly.path(*[(int(round(x)), int(round(y))) for x, y in pts])
            self.vec.draw(poly)
        else:
            self.d.polygon([(int(x), int(y)) for x, y in pts])

    @staticmethod
    def outset(pts, k):
        """The polygon grown by about k px (fine for these small convex shapes)."""
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        out = []
        for x, y in pts:
            dx, dy = x - cx, y - cy
            n = math.sqrt(dx * dx + dy * dy) or 1
            out.append((x + dx / n * k, y + dy / n * k))
        return out

    def dot(self, x, y, r, smooth=True):
        """A smooth-edged filled circle."""
        if self.vec and smooth:
            poly = picovector.Polygon()
            poly.circle(int(round(x)), int(round(y)), max(1, int(round(r))))
            self.vec.draw(poly)
        else:
            self.d.circle(int(x), int(y), max(1, int(r)))

    # ---- analog ----

    def draw_dial(self):
        d = self.d
        for i in range(60):
            a = i * math.pi / 30
            s, c = math.sin(a), -math.cos(a)
            if i % 5:
                d.set_pen(self.TICK)
                self.dot(CX + s * 206, CY + c * 206, 2)
            else:
                d.set_pen(self.ACCENT if i == 0 else self.INK)
                self.quad(CX + s * 178, CY + c * 178, CX + s * 210, CY + c * 210, 7, 7)

    # Layer 1 is cleared to black, which is see-through, and antialiased
    # edges blend with whatever is under them on their own layer: over black
    # they'd leave a dark rim. So each hand first gets an "underlay" a little
    # wider than itself in the background's own colour, for its edges to
    # blend into. Underlays are hard-edged (a soft edge would fade to black
    # itself) and all go down before any hand, so none covers another.

    def hand(self, angle, length, tail, w_base, w_tip, pen, part):
        s, c = math.sin(angle), -math.cos(angle)
        x1, y1 = CX - s * tail, CY - c * tail
        x2, y2 = CX + s * length, CY + c * length
        d = self.d
        if part == "under":
            d.set_pen(self.glow_pen(length * 0.6))
            self.quad(x1, y1, x2, y2, w_base + 3, w_tip + 3, False)
            self.dot(x2, y2, w_tip / 2 + 1.5, False)
        elif part == "shadow":
            d.set_pen(self.SHADOW)
            self.quad(x1 + 4, y1 + 5, x2 + 4, y2 + 5, w_base, w_tip)
        else:
            d.set_pen(pen)
            self.quad(x1, y1, x2, y2, w_base, w_tip)
            self.dot(x2, y2, w_tip / 2)

    def draw_analog(self, t, abbrev):
        h, m, s = t[3], t[4], t[5]
        # date and zone inside the dial, under the centre
        self.spaced("%s %d" % (DAYS[t[6]][:3].upper(), t[2]), CX, CY + 92, 0.93, self.DIM, 9, 3)
        self.spaced(abbrev[:6], CX, CY - 92, 0.72, self.TICK, 9, 2)
        tau = 2 * math.pi
        sa = tau * s / 60
        ss, sc = math.sin(sa), -math.cos(sa)
        hands = ((tau * ((h % 12) + m / 60.0 + s / 3600.0) / 12, 112, 18, 16, 9, self.INK),
                 (tau * (m + s / 60.0) / 60, 172, 22, 11, 6, self.INK),
                 (sa, 194, 44, 3, 3, self.ACCENT))
        d = self.d
        parts = ("shadow", "hand")
        if self.vec:
            parts = ("under",) + parts
            d.set_pen(self.glow_pen(40))
            self.dot(CX - ss * 44, CY - sc * 44, 7.5, False)
            self.dot(CX, CY, 11.5, False)
        for part in parts:
            for a, length, tail, wb, wt, pen in hands:
                self.hand(a, length, tail, wb, wt, pen, part)
        d.set_pen(self.ACCENT)
        self.dot(CX - ss * 44, CY - sc * 44, 6)
        self.dot(CX, CY, 10)
        d.set_pen(self.DARK)
        self.dot(CX, CY, 4)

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
        return [(px + (mid - py) * slant, py) for px, py in pts]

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
        passes = [(self.FAINT if ghost else pen, 0)]
        if self.vec and not ghost:
            # the ghost segment's colour underneath, for smooth edges (see hand())
            passes.insert(0, (self.FAINT, 1.5))
        for p, grow in passes:
            d.set_pen(p)
            for x, ch in zip(xs, hh + mm):
                segs = "abcdefg" if ghost else DIGITS.get(ch, "")
                for seg in segs:
                    pts = self.seg_points(x, self.TOP, self.DIGIT_W, self.DIGIT_H, self.SEG_T, seg)
                    self.shape(self.outset(pts, grow) if grow else pts, not grow)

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
            for p, grow in (((self.FAINT, 1.5), (self.TICK, 0)) if self.vec else ((self.TICK, 0),)):
                d.set_pen(p)
                for x in xs:
                    pts = self.seg_points(x, self.TOP, self.DIGIT_W, self.DIGIT_H, self.SEG_T, "g")
                    self.shape(self.outset(pts, grow) if grow else pts, not grow)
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
        self.dot(cx, cy, r)
        for i in range(8):
            a = i * math.pi / 4
            s, c = math.sin(a), math.cos(a)
            self.quad(cx + s * (r + 4), cy + c * (r + 4), cx + s * (r + 9), cy + c * (r + 9), 3, 3)

    def bell(self, cx, cy, r, pen):
        """A small bell from shapes: dome, flared rim, clapper."""
        d = self.d
        d.set_pen(pen)
        self.dot(cx, cy - r / 3, r * 2 / 3)
        self.shape([(cx - r * 2 / 3, cy - r / 3), (cx + r * 2 / 3, cy - r / 3),
                    (cx + r, cy + r * 2 / 3), (cx - r, cy + r * 2 / 3)])
        self.dot(cx, cy + r * 2 / 3 + r / 4, max(2, r / 4))
        self.dot(cx, cy - r, max(1, r / 6))

    def draw_badge(self):
        """Top left of the face: the alarm time, or when a snooze ends."""
        if not self.settings["alarm_on"]:
            return
        pen = self.TICK
        label = self.fmt_hm(self.settings["alarm"])
        if self.snooze_until:
            t = self.zone.local(self.snooze_until)[0]
            # short, to stay clear of the dial: "Zz 7:39" (it's never 9+ min away)
            label = "Zz " + self.fmt_hm(t[3] * 60 + t[4]).split(" ")[0]
            pen = self.ACCENT
        self.bell(36, 36, 11, pen)
        self.text_l(label, 58, 36, 0.6, pen)

    def draw_ring(self):
        d = self.d
        d.set_pen(self.SHEET)
        d.rectangle(0, RING_TOP, W, H - RING_TOP)
        self.bell(CX - 92, RING_TOP + 38, 14, self.ACCENT)
        self.text_l(self.fmt_hm(self.settings["alarm"]), CX - 66, RING_TOP + 38, 0.85, self.INK)
        pressed = self.pressed[1] if self.pressed and self.pressed[0] == "ring" else None
        h = 74
        d.set_pen(self.INK if pressed == 0 else self.ACCENT)
        d.rectangle(24, RING_BTN_Y - h // 2, 268, h)
        self.text_c("Snooze %d min" % (SNOOZE_S // 60), 24 + 134, RING_BTN_Y, 0.8, self.DARK, 3)
        d.set_pen(self.ACCENT if pressed == 1 else self.TRACK)
        d.rectangle(308, RING_BTN_Y - h // 2, 148, h)
        self.text_c("Stop", 308 + 74, RING_BTN_Y, 0.8, self.DARK if pressed == 1 else self.INK, 3)

    def switch(self, x, cy, on, pressed):
        d = self.d
        w, h = 76, 40
        d.set_pen(self.ACCENT if on else (self.DIM if pressed else self.TRACK))
        d.rectangle(x + h // 2, cy - h // 2, w - h, h)
        self.dot(x + h // 2, cy, h // 2)
        self.dot(x + w - h // 2, cy, h // 2)
        d.set_pen(self.INK)
        self.dot(x + w - h // 2 if on else x + h // 2, cy, h // 2 - 5)

    def draw_panel(self):
        d = self.d
        d.set_pen(self.SHEET)
        d.rectangle(0, SHEET_TOP, W, H - SHEET_TOP)
        d.set_pen(self.TRACK)
        d.rectangle(W // 2 - 24, SHEET_TOP + 10, 48, 4)

        # alarm: bell, on/off switch, time, and the steppers under it
        on = self.settings["alarm_on"]
        pressed = self.pressed[0] if self.pressed else None
        self.bell(52, ALARM_Y, 12, self.INK if on else self.DIM)
        self.switch(84, ALARM_Y, on, pressed == "alarm")
        playing = self.chime.playing
        d.set_pen(self.ACCENT if (playing or pressed == "test") else self.TRACK)
        d.rectangle(TEST_X, ALARM_Y - 22, TEST_W, 44)
        self.text_c("Stop" if playing else "Test", TEST_X + TEST_W // 2, ALARM_Y, 0.6,
                    self.DARK if (playing or pressed == "test") else self.INK)
        self.text_c(self.fmt_hm(self.settings["alarm"]), 364, ALARM_Y, 1.0,
                    self.INK if on else self.TICK, 3, 176)
        for i, label in enumerate(("Hr -", "Hr +", "Min -", "Min +")):
            x = STEP_X0 + i * (STEP_W + STEP_GAP)
            lit = self.pressed == ("step", i)
            d.set_pen(self.ACCENT if lit else self.TRACK)
            d.rectangle(x, STEP_Y - 22, STEP_W, 44)
            self.text_c(label, x + STEP_W // 2, STEP_Y, 0.6, self.DARK if lit else self.INK)

        # brightness slider
        self.sun(52, SLIDER_Y, 8)
        b = self.settings["brightness"]
        kx = int(SLIDER_X0 + (SLIDER_X1 - SLIDER_X0) * (b - MIN_BRIGHT) / (1 - MIN_BRIGHT))
        d.set_pen(self.TRACK)
        d.rectangle(SLIDER_X0, SLIDER_Y - 3, SLIDER_X1 - SLIDER_X0, 6)
        d.set_pen(self.ACCENT)
        d.rectangle(SLIDER_X0, SLIDER_Y - 3, kx - SLIDER_X0, 6)
        d.set_pen(self.INK)
        self.dot(kx, SLIDER_Y, 13)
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
