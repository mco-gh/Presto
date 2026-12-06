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
                      computer's setting. (Also switchable on the Presto.)

The time zone is stored as its daylight-saving rule, so the Presto switches
between summer and winter time by itself. If you've already run
tools/setup_spotify.py, its settings are kept. Only the standard library is used.
"""
import os
import sys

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
    out = presto_config.write_secrets({
        "WIFI_SSID": ssid,
        "WIFI_PASSWORD": password,
        "TIMEZONE": rule,
        "TIMEZONE_NAME": name,
        "CLOCK_24H": h24,
    })
    print("Wi-Fi: %s%s" % (ssid, "" if os.environ.get("WIFI_SSID") else " (already saved)"))
    print("Time zone: %s (rule %s), %s clock." % (name, rule, "24-hour" if h24 else "12-hour"))
    print("Wrote %s. Copy it to the Presto with: tools/deploy.sh --autostart clock" % os.path.relpath(out))


if __name__ == "__main__":
    main()
