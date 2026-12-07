"""Run Presto Clock on the desktop and save screenshots to sim/out/clock-*.png.

    python3 sim/clock_run.py

Drives the real clock code (src/pp/clock.py) with a fixed time in London
and scripted touches, checking brightness, face and 12/24h changes.
"""
import calendar
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from fakes import Presto  # noqa: E402
from pp import compat  # noqa: E402
from pp.clock import ClockApp, SLIDER_Y, SEG_Y, STEP_Y, RING_BTN_Y  # noqa: E402
from pp.compat import sleep_ms  # noqa: E402
from pp.tz import Zone  # noqa: E402

OUT = os.path.join(HERE, "out")


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def main():
    compat.CAN_WRITE_FLASH = True     # exercise saving here; the device default is off
    presto = Presto()
    clock = Clock(calendar.timegm((2027, 7, 3, 9, 9, 36)))     # 10:09:36 BST, a Saturday
    synced = []
    settings = os.path.join(tempfile.mkdtemp(), "clock_settings.json")
    app = ClockApp(presto, Zone("GMT0BST,M3.5.0/1,M10.5.0"), clock, lambda: synced.append(1),
                   settings_file=settings, zone_label="London")
    t = presto.touch

    def steps(n=3):
        for _ in range(n):
            app.step()

    def tap(x, y):
        t.x, t.y, t.state = x, y, True
        app.step()
        t.state = False
        steps()

    def drag(x0, y0, x1, y1, n=10):
        t.x, t.y, t.state = x0, y0, True
        app.step()
        for i in range(1, n + 1):
            t.x, t.y = x0 + (x1 - x0) * i // n, y0 + (y1 - y0) * i // n
            sleep_ms(5)
            app.step()
        sleep_ms(120)
        app.step()
        t.state = False
        app.step()

    def shot(name):
        path = os.path.join(OUT, "clock-%s.png" % name)
        presto.save(path)
        print("saved", os.path.relpath(path))

    steps()
    assert synced, "should sync from NTP once idle"
    shot("1-analog")

    tap(240, 200)
    assert app.panel
    shot("2-settings")
    tap(SLIDER := 96 + int(288 * 0.35), SLIDER_Y)
    assert abs(presto.backlight - 0.37) < 0.03, presto.backlight
    tap(180, SEG_Y)                   # Digital
    assert app.settings["face"] == "digital"
    shot("3-settings-digital")
    tap(240, 100)                     # tap the face: sheet closes
    assert not app.panel
    clock.t += 1
    steps()
    shot("4-digital-12h")

    drag(240, 380, 240, 120)          # drag up: brighter, gauge shows
    assert presto.backlight > 0.9, presto.backlight
    assert app.gauge_until
    shot("5-brightness-gauge")

    tap(240, 200)
    tap(400, SEG_Y)                   # 24h
    assert app.settings["h24"]
    tap(240, 100)
    clock.t = calendar.timegm((2027, 12, 31, 22, 58, 20))  # winter: GMT
    steps()
    shot("6-digital-24h-winter")

    drag(400, 200, 80, 210)           # swipe left: analog again
    assert app.settings["face"] == "analog", app.settings
    steps()
    sleep_ms(900)
    steps()
    import json
    with open(settings) as f:
        saved = json.load(f)
    assert saved["face"] == "analog" and saved["h24"] and saved["brightness"] > 0.9, saved

    # with saving off (the device default), nothing is written
    compat.CAN_WRITE_FLASH = False
    os.remove(settings)
    tap(240, 200)
    tap(240, SLIDER_Y)
    steps()
    sleep_ms(900)
    steps()
    assert not os.path.exists(settings), "must not write flash by default"
    compat.CAN_WRITE_FLASH = True

    # the alarm: set it for 7:30 on the sheet, then let it ring
    class Buzzer:
        def __init__(self):
            self.tones = []

        def set_tone(self, freq, duty=0.5):
            self.tones.append((freq, duty))

    buzzer = Buzzer()
    presto3 = Presto()
    t = presto3.touch
    clock3 = Clock(calendar.timegm((2027, 7, 5, 6, 29, 50)))    # 07:29:50 BST, Monday
    app = ClockApp(presto3, Zone("GMT0BST,M3.5.0/1,M10.5.0"), clock3, None,
                   settings_file=os.path.join(tempfile.mkdtemp(), "a.json"), zone_label="London",
                   buzzer=buzzer)
    presto = presto3
    steps()
    tap(240, 100)
    for _ in range(6):
        tap(404, STEP_Y)              # Min +, six times: 7:30
    assert app.settings["alarm"] == 7 * 60 + 30 and app.settings["alarm_on"], app.settings
    shot("8-alarm-settings")
    tap(240, 100)                     # close the sheet
    clock3.t += 10
    steps()
    assert app.ringing, "rings at 7:30"
    for _ in range(40):
        steps(1)
        sleep_ms(10)
    assert any(f for f, d in buzzer.tones)
    shot("9-alarm-ringing")
    tap(240, 100)                     # snooze
    assert not app.ringing and app.snooze_until
    clock3.t += 1
    steps()
    shot("10-alarm-snoozed")
    tap(380, RING_BTN_Y)

    # a Presto whose clock was never set, before NTP answers
    presto2 = Presto()
    fresh = ClockApp(presto2, Zone("UTC0"), Clock(calendar.timegm((2021, 1, 1, 0, 0, 5))), None,
                     settings_file=os.path.join(tempfile.mkdtemp(), "s.json"))
    fresh.step()
    presto2.save(os.path.join(OUT, "clock-7-unsynced.png"))
    print("saved sim/out/clock-7-unsynced.png")
    print("all clock checks passed")


if __name__ == "__main__":
    main()
