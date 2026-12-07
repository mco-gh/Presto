#!/usr/bin/env python3
"""Presto Clock setup: write Wi-Fi and time zone settings to src/secrets.py.

Run on your computer. Wi-Fi is shared by both apps (WIFI_SSID/WIFI_PASSWORD in
src/secrets.py), so if tools/setup_spotify.py already saved it, nothing needs
setting. Otherwise, or to change networks, set these environment variables:

    WIFI_SSID         the network the Presto should join
    WIFI_PASSWORD     its password

Optional:
    PRESTO_TIMEZONE   a zone like "Europe/London" or "America/New_York" (or a
                      POSIX rule like "GMT0BST,M3.5.0/1,M10.5.0"). Default:
                      this computer's own time zone.
    PRESTO_CLOCK_24H  1 for a 24-hour clock, 0 for 12-hour. Default: this
                      computer's setting.
    PRESTO_CLOCK_FACE analog or digital. Default: analog.
    PRESTO_CLOCK_BRIGHTNESS  10-100 (percent). Default: 70.
    PRESTO_CLOCK_ALARM  an alarm time like 6:45 or 18:30 (24-hour), or "off".
                      Default: off (or whatever was set before).
    PRESTO_CLOCK_TZ_AUTO  0 to keep the time zone fixed; 1 (the default) to
                      let the Presto work out which zone it's in each day,
                      from where its Wi-Fi is, and follow you if you move it.

All of these can also be changed on the Presto; those changes last until it
restarts, and these are what it starts with.

The time zone is stored as its daylight-saving rule, so the Presto switches
between summer and winter time by itself. If you've already run
tools/setup_spotify.py, its settings are kept. Only the standard library is used.
"""
import os
import sys

import make_zones
import presto_config


def main():
    existing = presto_config.read_secrets()
    ssid = os.environ.get("WIFI_SSID", "").strip() or existing.get("WIFI_SSID", "")
    password = os.environ.get("WIFI_PASSWORD", "")
    if not password:
        password = existing.get("WIFI_PASSWORD", "")
    if not ssid:
        sys.exit("No Wi-Fi saved yet: set WIFI_SSID and WIFI_PASSWORD (see the README).")
    try:
        rule, name = presto_config.detect_timezone()
    except (OSError, ValueError) as e:
        sys.exit("Couldn't work out the time zone (%s). Set PRESTO_TIMEZONE, e.g. Europe/London." % e)
    h24 = presto_config.prefers_24h()
    updates = {
        "WIFI_SSID": ssid,
        "WIFI_PASSWORD": password,
        "TIMEZONE": rule,
        "TIMEZONE_NAME": name,
        "CLOCK_24H": h24,
    }
    face = os.environ.get("PRESTO_CLOCK_FACE", "").strip().lower()
    if face:
        if face not in ("analog", "digital"):
            sys.exit("PRESTO_CLOCK_FACE must be analog or digital.")
        updates["CLOCK_FACE"] = face
    bright = os.environ.get("PRESTO_CLOCK_BRIGHTNESS", "").strip().rstrip("%")
    if bright:
        try:
            pct = float(bright)
        except ValueError:
            sys.exit("PRESTO_CLOCK_BRIGHTNESS must be a number from 10 to 100.")
        updates["CLOCK_BRIGHTNESS"] = round(max(10.0, min(100.0, pct)) / 100.0, 2)
    alarm = os.environ.get("PRESTO_CLOCK_ALARM", "").strip().lower()
    if alarm:
        if alarm in ("off", "none", "no", "0"):
            updates["CLOCK_ALARM"] = ""
        else:
            try:
                h, m = (int(v) for v in alarm.split(":"))
                assert 0 <= h < 24 and 0 <= m < 60
            except (ValueError, AssertionError):
                sys.exit("PRESTO_CLOCK_ALARM must be a 24-hour time like 6:45, or off.")
            updates["CLOCK_ALARM"] = "%02d:%02d" % (h, m)
    auto = os.environ.get("PRESTO_CLOCK_TZ_AUTO", "").strip().lower()
    if auto:
        updates["CLOCK_TZ_AUTO"] = auto not in ("0", "false", "no", "off")
    make_zones.main()          # the rules the Presto picks from when it moves
    out = presto_config.write_secrets(updates)
    print("Wi-Fi: %s%s" % (ssid, "" if os.environ.get("WIFI_SSID") else " (already saved)"))
    print("Time zone: %s (rule %s), %s clock." % (name, rule, "24-hour" if h24 else "12-hour"))
    saved_alarm = updates.get("CLOCK_ALARM", existing.get("CLOCK_ALARM", ""))
    print("Alarm: %s" % (saved_alarm or "off"))
    auto_on = updates.get("CLOCK_TZ_AUTO", existing.get("CLOCK_TZ_AUTO", True))
    print("Time zone changes: %s" % ("followed automatically" if auto_on else "off (fixed zone)"))
    print("Wrote %s. Copy it to the Presto with: tools/deploy.sh --autostart clock" % os.path.relpath(out))


if __name__ == "__main__":
    main()
