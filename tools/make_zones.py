#!/usr/bin/env python3
"""Write src/zones.txt: every time zone's name and POSIX daylight-saving rule,
one per line ("Europe/London GMT0BST,M3.5.0/1,M10.5.0"), sorted.

The clock looks up the zone it's in (pp/tzdetect.py) in this file, so it can
follow you to a new time zone and still switch between summer and winter
time offline. The rules come from this computer's time-zone database, so
re-run this (and redeploy) after an OS update if a government has changed
its rules. Only the standard library is used.
"""
import os
import zoneinfo

import presto_config

OUT = os.path.join(presto_config.ROOT, "src", "zones.txt")


def main():
    lines = []
    for name in sorted(zoneinfo.available_timezones()):
        if name.startswith(("posix/", "right/", "Etc/")) or name in ("localtime", "Factory"):
            continue
        try:
            rule = presto_config.posix_rule(name)
        except (OSError, ValueError):
            continue
        if " " in rule:
            continue
        lines.append("%s %s" % (name, rule))
    # UTC under its usual names
    for name in ("UTC", "Etc/UTC", "GMT", "Etc/GMT"):
        if not any(l.startswith(name + " ") for l in lines):
            lines.append("%s UTC0" % name)
    lines.sort()
    with open(OUT, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("Wrote %d zones to %s (%d bytes)" % (len(lines), os.path.relpath(OUT), os.path.getsize(OUT)))


if __name__ == "__main__":
    main()
