"""The alarm: a soft, slowly rising chime that snoozes or stops at a touch."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pp import chime as C  # noqa: E402
from pp import compat  # noqa: E402
from pp.clock import ClockApp, STEP_Y, ALARM_Y, RING_BTN_Y, SNOOZE_S, TEST_X, parse_hm  # noqa: E402
from pp.tz import Zone, utc_mktime  # noqa: E402
from test_clock import Presto  # noqa: E402


class Buzzer:
    def __init__(self):
        self.tones = []

    def set_tone(self, freq, duty=0.5):
        self.tones.append((freq, duty))

    @property
    def on(self):
        return bool(self.tones) and self.tones[-1][0] > 0


class ChimeTests(unittest.TestCase):
    def play(self, until_ms, step=10):
        b = Buzzer()
        c = C.Chime(b)
        c.begin(0)
        for t in range(0, until_ms, step):
            if not c.update(t):
                break
        return b, c

    def test_starts_soft_and_builds_to_full(self):
        b, _ = self.play(20 * 60 * 1000, step=20)
        duties = [d for f, d in b.tones if f]
        first = [d for f, d in b.tones[:60] if f]
        self.assertLessEqual(max(first), C.QUIET_DUTY + 1e-9)
        # soft, but enough to move the piezo (0.6% was silent on the device)
        self.assertGreaterEqual(max(first), 0.2)
        self.assertAlmostEqual(max(duties), C.LOUD_DUTY, places=2)
        self.assertLessEqual(C.LOUD_DUTY, 0.5)     # 50% is the most a duty cycle gives

    def test_notes_fade_rather_than_cut_off(self):
        peaks = [C.note_duty(1.0, t) for t in range(0, C.NOTE_MS, 10)]
        top = peaks.index(max(peaks))
        self.assertLess(top, 5)                   # a quick rise...
        self.assertTrue(all(a >= b for a, b in zip(peaks[top:], peaks[top + 1:])))   # ...then fading
        self.assertAlmostEqual(peaks[-1], C.FADE_TO, delta=0.05)   # fades, but stays audible

    def test_preview_plays_three_phrases_then_stops(self):
        b = Buzzer()
        c = C.Chime(b)
        c.preview(0)
        t = 0
        while c.update(t):
            t += 10
        self.assertFalse(b.on)
        peaks = []
        for f, d in b.tones:
            if f == C.PHRASE[0] and d > 0:
                peaks.append(d)
        self.assertAlmostEqual(max(peaks), C.LOUD_DUTY, places=2)
        self.assertLess(t, 3 * (C.PHRASE_MS + C.PREVIEW_GAP_MS) + 100)

    def test_phrases_get_closer_together(self):
        c = C.Chime(None)
        self.assertGreater(c.gap_ms(0), c.gap_ms(C.RAMP_MS))

    def test_gives_up_and_goes_quiet(self):
        b, c = self.play(C.GIVE_UP_MS + 1000, step=50)
        self.assertFalse(c.playing)
        self.assertFalse(b.on)


class AlarmTests(unittest.TestCase):
    def setUp(self):
        compat.CAN_WRITE_FLASH = False
        self.p = Presto()
        self.buzzer = Buzzer()
        self.now = [utc_mktime(2027, 7, 3, 5, 59, 58)]       # 06:59:58 BST
        self.app = ClockApp(self.p, Zone("GMT0BST,M3.5.0/1,M10.5.0"), lambda: self.now[0], None,
                            settings_file=os.devnull + "/none", alarm="07:00", buzzer=self.buzzer)
        self.app.step()

    def tick(self, n=1):
        for _ in range(n):
            self.now[0] += 1
            self.app.step()

    def tap(self, x, y):
        t = self.p.touch
        t.x, t.y, t.state = x, y, True
        self.app.step()
        t.state = False
        self.app.step()

    def test_parse(self):
        self.assertEqual(parse_hm("6:45"), 405)
        self.assertEqual(parse_hm("07:00"), 420)
        self.assertIsNone(parse_hm(""))
        self.assertIsNone(parse_hm(None))
        self.assertIsNone(parse_hm("25:00"))

    def test_rings_at_the_alarm_time_once(self):
        self.tick()
        self.assertFalse(self.app.ringing)
        self.tick()                                   # 07:00:00
        self.assertTrue(self.app.ringing)
        self.tap(240, 100)                            # stop it by snoozing... then Stop
        self.tick(SNOOZE_S)
        self.assertTrue(self.app.ringing, "rings again after the snooze")
        self.tap(380, RING_BTN_Y)                     # Stop
        self.assertFalse(self.app.ringing)
        self.assertFalse(self.buzzer.on)
        self.tick(120)
        self.assertFalse(self.app.ringing, "not again the same morning")

    def test_snooze_from_a_tap_anywhere(self):
        self.tick(2)
        self.tap(240, 100)
        self.assertFalse(self.app.ringing)
        self.assertFalse(self.buzzer.on)
        self.assertEqual(self.app.snooze_until, self.now[0] + SNOOZE_S)

    def test_screen_brightens_while_ringing(self):
        self.app.set_brightness(0.1)
        self.tick(2)
        self.app.ring_t0 -= 60 * 1000                  # a minute in
        self.app.step()
        self.assertGreater(self.p.backlight, 0.6)
        self.tap(380, RING_BTN_Y)
        self.assertAlmostEqual(self.p.backlight, 0.1)

    def test_off_means_silent(self):
        self.app.settings["alarm_on"] = False
        self.tick(5)
        self.assertFalse(self.app.ringing)

    def test_steppers_and_switch(self):
        self.app.settings["alarm_on"] = False
        self.tap(240, 100)                            # open the sheet
        self.assertTrue(self.app.panel)
        self.tap(24 + 110 + 50, STEP_Y)               # Hr +
        self.assertEqual(self.app.settings["alarm"], 8 * 60)
        self.assertTrue(self.app.settings["alarm_on"], "changing the time switches it on")
        self.tap(24 + 3 * 110 + 50, STEP_Y)           # Min +
        self.assertEqual(self.app.settings["alarm"], 8 * 60 + 5)
        self.tap(24 + 50, STEP_Y)                     # Hr - (wraps past midnight)
        for _ in range(8):
            self.tap(24 + 50, STEP_Y)
        self.assertEqual(self.app.settings["alarm"], 23 * 60 + 5)
        self.tap(120, ALARM_Y)                        # the switch
        self.assertFalse(self.app.settings["alarm_on"])

    def test_test_button_plays_and_stops(self):
        self.tap(240, 100)                            # open the sheet
        self.tap(TEST_X + 20, ALARM_Y)
        self.assertTrue(self.app.chime.playing)
        compat.sleep_ms(60)                           # past the note's 30 ms fade-in
        self.app.step()
        self.assertTrue(self.buzzer.on)
        self.tap(TEST_X + 20, ALARM_Y)                # tap again: stop
        self.assertFalse(self.app.chime.playing)
        self.assertFalse(self.buzzer.on)
        self.assertFalse(self.app.ringing)

    def test_holding_a_step_button_repeats(self):
        self.tap(240, 100)
        t = self.p.touch
        t.x, t.y, t.state = 24 + 3 * 110 + 50, STEP_Y, True
        self.app.step()
        self.assertEqual(self.app.settings["alarm"], 7 * 60 + 5)
        compat.sleep_ms(450 + 4 * 115)
        for _ in range(5):
            self.app.step()
            compat.sleep_ms(115)
        t.state = False
        self.app.step()
        self.assertGreaterEqual(self.app.settings["alarm"], 7 * 60 + 20)

    def test_setting_it_to_now_does_not_ring_at_once(self):
        self.tick(2)                                  # 07:00, ringing
        self.tap(380, RING_BTN_Y)
        self.tap(240, 100)
        self.tap(24 + 110 + 50, STEP_Y)               # 8:00
        self.tap(24 + 50, STEP_Y)                     # back to 7:00, which is now
        self.tick(3)
        self.assertFalse(self.app.ringing)


if __name__ == "__main__":
    unittest.main()
