"""Clock settings saved to (and read back from) the SD card."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pp import compat, sd  # noqa: E402
from pp.clock import ClockApp, SLIDER_Y, STEP_Y  # noqa: E402
from pp.tz import Zone, utc_mktime  # noqa: E402
from test_clock import Presto  # noqa: E402


class SettingsTests(unittest.TestCase):
    def setUp(self):
        compat.CAN_WRITE_FLASH = False
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.path = os.path.join(self.dir, "clock_settings.json")

    def app(self, can_save=True, **kw):
        p = Presto()
        a = ClockApp(p, Zone("UTC0"), lambda: utc_mktime(2027, 7, 3, 10, 9, 36), None,
                     settings_file=self.path, can_save=can_save, **kw)
        a.step()
        return a, p

    def tap(self, app, p, x, y):
        t = p.touch
        t.x, t.y, t.state = x, y, True
        app.step()
        t.state = False
        app.step()

    def save_now(self, app):
        app.save_due = compat.ticks_ms() - 1
        app.step()

    def test_changes_survive_a_restart(self):
        a, p = self.app()
        self.tap(a, p, 240, 100)                     # open the sheet
        self.tap(a, p, 24 + 110 + 50, STEP_Y)        # Hr +: 8:00, alarm on
        self.tap(a, p, 120, SLIDER_Y)                # dim
        self.save_now(a)
        with open(self.path) as f:
            saved = json.load(f)
        self.assertEqual((saved["alarm"], saved["alarm_on"]), (8 * 60, True))
        b, _ = self.app(alarm=None, brightness=0.9)  # power-on values from secrets.py...
        self.assertEqual(b.settings["alarm"], 8 * 60)  # ...lose to the saved ones
        self.assertTrue(b.settings["alarm_on"])
        self.assertLess(b.settings["brightness"], 0.5)

    def test_nothing_written_without_a_safe_place(self):
        a, p = self.app(can_save=False)
        self.tap(a, p, 240, 100)
        self.tap(a, p, 24 + 110 + 50, STEP_Y)
        self.save_now(a)
        self.assertFalse(os.path.exists(self.path))

    def test_unchanged_settings_are_not_rewritten(self):
        a, _ = self.app()
        self.save_now(a)
        self.assertFalse(os.path.exists(self.path))

    def test_a_damaged_file_is_ignored(self):
        with open(self.path, "w") as f:
            f.write('{"brightness": "lots", "face": "sundial", "alarm": 99999, "h24": true')
        a, _ = self.app(face="digital")
        self.assertEqual(a.settings["face"], "digital")
        with open(self.path, "w") as f:
            json.dump({"brightness": "lots", "face": "sundial", "alarm": 99999, "h24": True}, f)
        a, _ = self.app(face="digital")
        self.assertEqual(a.settings["face"], "digital")
        self.assertEqual(a.settings["alarm"], 7 * 60)

    def test_write_swaps_in_a_complete_file(self):
        sd.write_text(self.path, "one")
        sd.write_text(self.path, "two")
        self.assertEqual(sd.read_text(self.path), "two")
        self.assertFalse(os.path.exists(self.path + ".tmp"))
        os.remove(self.path)                         # as if power failed mid-swap
        with open(self.path + ".tmp", "w") as f:
            f.write("three")
        self.assertEqual(sd.read_text(self.path), "three")

    def test_mount_without_a_card(self):
        self.assertIsNone(sd.mount())                # no Presto, no card: just None


if __name__ == "__main__":
    unittest.main()
