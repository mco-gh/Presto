"""Shared by the setup scripts: find this computer's time zone rule and merge
settings into src/secrets.py without losing what another script wrote."""

import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS = os.path.join(ROOT, "src", "secrets.py")
ZONEINFO_DIRS = ("/var/db/timezone/zoneinfo", "/usr/share/zoneinfo")

ORDER = ["WIFI_SSID", "WIFI_PASSWORD", "TIMEZONE", "TIMEZONE_NAME", "CLOCK_24H", "CLOCK_FACE",
         "CLOCK_BRIGHTNESS", "CLOCK_ALARM", "CLOCK_TZ_AUTO",
         "SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "SPOTIFY_REFRESH_TOKEN", "SPOTIFY_DEVICE_ID"]


def _tzif_footer(path):
    """TZif v2+ files end with "\\n<POSIX TZ rule>\\n"."""
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"TZif"):
        raise ValueError("%s isn't a time zone file" % path)
    footer = data.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode()
    if not footer or not re.match(r"^[<A-Za-z]", footer):
        raise ValueError("%s has no POSIX rule" % path)
    return footer


def posix_rule(name):
    for d in ZONEINFO_DIRS:
        path = os.path.join(d, name)
        if os.path.isfile(path):
            return _tzif_footer(path)
    raise ValueError("Unknown time zone %r" % name)


def local_zone_name():
    target = os.path.realpath("/etc/localtime")
    for d in ZONEINFO_DIRS:
        d = os.path.realpath(d)
        if target.startswith(d + os.sep):
            return target[len(d) + 1:]
    return None


def detect_timezone():
    """(rule, name). PRESTO_TIMEZONE may name a zone ("Europe/London") or
    give a POSIX rule outright ("GMT0BST,M3.5.0/1,M10.5.0")."""
    override = os.environ.get("PRESTO_TIMEZONE", "").strip()
    if override:
        if "/" in override or override in ("UTC", "GMT"):
            return posix_rule(override), override
        return override, override
    name = local_zone_name()
    if name:
        return posix_rule(name), name
    return _tzif_footer("/etc/localtime"), "local"


def prefers_24h():
    """The Mac's own clock setting, else a guess from the region."""
    env = os.environ.get("PRESTO_CLOCK_24H", "").strip().lower()
    if env:
        return env in ("1", "true", "yes", "24")
    try:
        forced = subprocess.run(["defaults", "read", "-g", "AppleICUForce24HourTime"],
                                capture_output=True, text=True).stdout.strip()
        if forced in ("1", "0"):
            return forced == "1"
        locale = subprocess.run(["defaults", "read", "-g", "AppleLocale"],
                                capture_output=True, text=True).stdout.strip()
        return not re.search(r"_(US|CA|AU|NZ|PH|IN|EG|SA)\b", locale)
    except OSError:
        return False


def read_secrets():
    values = {}
    if os.path.exists(SECRETS):
        ns = {}
        with open(SECRETS) as f:
            exec(f.read(), ns)
        values = {k: v for k, v in ns.items() if k.isupper()}
    return values


def write_secrets(updates):
    values = read_secrets()
    values.update(updates)
    keys = [k for k in ORDER if k in values] + sorted(k for k in values if k not in ORDER)
    lines = ["# Written by tools/setup_*.py. Private: keep this file out of git."]
    for k in keys:
        lines.append("%s = %r" % (k, values[k]))
    with open(SECRETS, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(SECRETS, 0o600)
    return SECRETS
