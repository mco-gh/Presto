# Work out which time zone the Presto is in, so the clock follows you when
# you move it.
#
# Network time (NTP) only gives UTC. For the zone, ask a free IP geolocation
# service where this Wi-Fi's public address is; it answers with a zone name
# like "Europe/London". (It's usually right to the region; a VPN or some
# mobile hotspots can fool it, which is why setup can turn this off.) Then
# look that name up in zones.txt, the daylight-saving rules for every zone,
# written by tools/make_zones.py, so summer/winter time still switches offline.

from pp.compat import json

# Tried in order until one answers. No keys or sign-up; each sees only the
# Presto's public IP address, like any website would.
SERVICES = (
    ("https://get.geojs.io/v1/ip/geo.json", "geojs"),
    ("https://ipwho.is/?fields=timezone", "ipwho"),
    ("https://ipapi.co/timezone/", "text"),
)
HEADERS = {}
NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/_+-"


def zone_label(name):
    """ "America/New_York" -> "New York"; "" for names without a place."""
    if not name or "/" not in name:
        return ""
    return name.split("/")[-1].replace("_", " ")


def _valid(name):
    return bool(name) and len(name) < 64 and "/" in name and all(c in NAME_CHARS for c in name) \
        or name == "UTC"


def _parse(kind, body):
    text = body.decode() if isinstance(body, bytes) else body
    if kind == "text":
        return text.strip()
    data = json.loads(text)
    if kind == "geojs":
        return data.get("timezone")
    tz = data.get("timezone")
    return tz.get("id") if isinstance(tz, dict) else tz


def locate(request=None):
    """The zone name this network looks to be in. request(url) -> (status,
    body); defaults to HTTPS via pp.http. Raises OSError if no service answers."""
    pool = None
    if request is None:
        from pp import http
        pool = http.Pool()

        def request(url):
            return pool.request("GET", url, headers=HEADERS)
    errors = []
    try:
        for url, kind in SERVICES:
            try:
                status, body = request(url)
                if status != 200:
                    raise OSError("HTTP %d" % status)
                name = _parse(kind, body)
                if _valid(name):
                    return name
                raise ValueError("odd answer %r" % (name,))
            except Exception as e:      # try the next service
                errors.append("%s: %s" % (url.split("/")[2], e))
    finally:
        if pool:
            pool.close()             # one lookup a day: don't hold sockets open
    raise OSError("time zone lookup failed (" + "; ".join(errors) + ")")


def rule_for(name, path="zones.txt"):
    """The POSIX rule for a zone name from zones.txt, or None. Reads a line
    at a time, so the whole table never sits in memory."""
    prefix = name + " "
    try:
        with open(path) as f:
            for line in f:
                if line.startswith(prefix):
                    return line[len(prefix):].strip()
    except OSError:
        pass
    return None


def detect(path="zones.txt", request=None):
    """(name, rule) for where the Presto is now. Raises OSError on failure."""
    name = locate(request)
    rule = rule_for(name, path)
    if not rule:
        raise OSError("no rule for %s in %s" % (name, path))
    return name, rule
