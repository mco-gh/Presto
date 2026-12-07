# Presto Clock: a clock for the Pimoroni Presto that sets itself from network
# time, works out which time zone it's in, and handles daylight saving on its own. Drag up/down to change the
# brightness; tap for settings (and the alarm); swipe sideways to change the face.
# Copy src/ to the Presto (tools/deploy.sh does it) and run this file.
import time

import network
from presto import Presto

from pp import compat, sd, tzdetect
from pp.clock import ClockApp, SETTINGS_FILE
from pp.tz import Zone

presto = Presto(ambient_light=False, full_res=True, layers=2)
try:
    from presto import Buzzer
    buzzer = Buzzer(43)         # the Presto's piezo
except Exception as e:          # older firmware: no Buzzer class, so a silent alarm
    print("no buzzer:", e)
    buzzer = None
for i in range(7):
    presto.set_led_rgb(i, 0, 0, 0)

try:
    import secrets
except ImportError:
    secrets = None

rule = getattr(secrets, "TIMEZONE", "") or "UTC0"
name = getattr(secrets, "TIMEZONE_NAME", "") or ""
try:
    zone = Zone(rule)
except ValueError as e:
    print("bad TIMEZONE %r: %s; using UTC" % (rule, e))
    zone = Zone("UTC0")

wlan = network.WLAN(network.STA_IF)


def online():
    """Join Wi-Fi if we aren't on it."""
    if not wlan.isconnected():
        presto.connect()
        t0 = time.ticks_ms()
        while not wlan.isconnected() and time.ticks_diff(time.ticks_ms(), t0) < 15000:
            time.sleep_ms(100)
        if not wlan.isconnected():
            raise OSError("Wi-Fi not connected")


def sync():
    """Set the RTC to UTC from NTP."""
    online()
    import ntptime
    ntptime.settime()


def locate():
    """(zone name, rule) for where this Wi-Fi is, from zones.txt."""
    online()
    return tzdetect.detect("zones.txt")


# Power-on settings come from secrets.py (tools/setup_clock.py). Changes made
# on the screen are saved to the microSD card if there is one, and win over
# secrets.py from then on. Without a card they last until the Presto restarts
# (writing to its own flash can freeze it; see pp/compat.CAN_WRITE_FLASH).
card = sd.mount()
if card:
    settings_file, can_save = card + "/clock_settings.json", True
else:
    settings_file, can_save = SETTINGS_FILE, compat.CAN_WRITE_FLASH
print("clock settings:", settings_file if can_save else "not saved (no SD card)")

ClockApp(presto, zone, time.time, sync, settings_file=settings_file, can_save=can_save,
         zone_name=name, locate=locate,
         # follow the Presto to new time zones, unless setup pinned it
         tz_auto=getattr(secrets, "CLOCK_TZ_AUTO", True),
         h24=getattr(secrets, "CLOCK_24H", False),
         brightness=getattr(secrets, "CLOCK_BRIGHTNESS", 0.7),
         face=getattr(secrets, "CLOCK_FACE", "analog"),
         alarm=getattr(secrets, "CLOCK_ALARM", None),
         buzzer=buzzer).run()
