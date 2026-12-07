# Presto Clock: a clock for the Pimoroni Presto that sets itself from network
# time and handles daylight saving on its own. Drag up/down to change the
# brightness; tap for settings (and the alarm); swipe sideways to change the face.
# Copy src/ to the Presto (tools/deploy.sh does it) and run this file.
import time

import network
from presto import Presto

from pp.clock import ClockApp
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
label = name.split("/")[-1].replace("_", " ") if "/" in name else ""
try:
    zone = Zone(rule)
except ValueError as e:
    print("bad TIMEZONE %r: %s; using UTC" % (rule, e))
    zone = Zone("UTC0")

wlan = network.WLAN(network.STA_IF)


def sync():
    """Set the RTC to UTC from NTP, joining Wi-Fi first if needed."""
    if not wlan.isconnected():
        presto.connect()
        t0 = time.ticks_ms()
        while not wlan.isconnected() and time.ticks_diff(time.ticks_ms(), t0) < 15000:
            time.sleep_ms(100)
        if not wlan.isconnected():
            raise OSError("Wi-Fi not connected")
    import ntptime
    ntptime.settime()


# Power-on settings come from secrets.py (tools/setup_clock.py). Changes made
# on the screen last until the Presto restarts; see pp/compat.CAN_WRITE_FLASH.
ClockApp(presto, zone, time.time, sync, zone_label=label,
         h24=getattr(secrets, "CLOCK_24H", False),
         brightness=getattr(secrets, "CLOCK_BRIGHTNESS", 0.7),
         face=getattr(secrets, "CLOCK_FACE", "analog"),
         alarm=getattr(secrets, "CLOCK_ALARM", None),
         buzzer=buzzer).run()
