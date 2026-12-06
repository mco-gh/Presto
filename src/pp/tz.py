# Local time from UTC using a POSIX TZ rule, e.g. "GMT0BST,M3.5.0/1,M10.5.0"
# or "EST5EDT,M3.2.0,M11.1.0". The setup script copies the rule from your
# computer's time zone, so daylight saving switches on its own, offline, with
# nothing to adjust by hand. (Only a government changing the rules would need
# the setup script run again.)
#
# Times are handled as seconds since the epoch in UTC. On the Presto, NTP
# sets the RTC to UTC, so time.time()/gmtime()/mktime() are all UTC.

import time

def _days(y, m, d):
    """Days since 1970-01-01 for a proleptic Gregorian date (pure arithmetic,
    so it never depends on the platform's own time zone)."""
    y -= m <= 2
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


_EPOCH_DAYS = None


def utc_mktime(y, mo, d, h=0, mi=0, s=0):
    """Seconds since this platform's epoch (1970, or 2000 on some boards)."""
    global _EPOCH_DAYS
    if _EPOCH_DAYS is None:
        e = time.gmtime(0)
        _EPOCH_DAYS = _days(e[0], e[1], e[2])
    return (_days(y, mo, d) - _EPOCH_DAYS) * 86400 + h * 3600 + mi * 60 + s


def gmtime(secs):
    """(year, month, mday, hour, minute, second, weekday Mon=0, yearday)"""
    t = time.gmtime(int(secs))
    return tuple(t[:8])


def _is_leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def _days_in_month(y, m):
    if m == 2:
        return 29 if _is_leap(y) else 28
    return 30 if m in (4, 6, 9, 11) else 31


def _weekday(y, m, d):
    """Sunday=0 .. Saturday=6 (POSIX numbering)."""
    return (gmtime(utc_mktime(y, m, d))[6] + 1) % 7


class _Reader:
    def __init__(self, s):
        self.s = s
        self.i = 0

    def peek(self):
        return self.s[self.i] if self.i < len(self.s) else ""

    def take(self, ch):
        if self.peek() == ch:
            self.i += 1
            return True
        return False

    def name(self):
        if self.take("<"):
            j = self.s.index(">", self.i)
            out = self.s[self.i:j]
            self.i = j + 1
            return out
        j = self.i
        while self.i < len(self.s) and self.s[self.i].isalpha():
            self.i += 1
        if self.i - j < 3:
            raise ValueError("bad zone name in %r" % self.s)
        return self.s[j:self.i]

    def number(self):
        j = self.i
        while self.i < len(self.s) and self.s[self.i].isdigit():
            self.i += 1
        if j == self.i:
            raise ValueError("expected a number in %r" % self.s)
        return int(self.s[j:self.i])

    def hms(self):
        """[+-]hh[:mm[:ss]] -> seconds."""
        sign = 1
        if self.take("-"):
            sign = -1
        else:
            self.take("+")
        secs = self.number() * 3600
        if self.take(":"):
            secs += self.number() * 60
            if self.take(":"):
                secs += self.number()
        return sign * secs


class Zone:
    def __init__(self, rule):
        rule = (rule or "UTC0").strip()
        self.rule = rule
        r = _Reader(rule)
        self.std_name = r.name()
        self.std_off = -r.hms()          # POSIX offsets are west-positive
        self.dst_name = None
        self.dst_off = self.std_off
        self.start = self.end = None
        if r.peek() and r.peek() != ",":
            self.dst_name = r.name()
            if r.peek() and r.peek() != ",":
                self.dst_off = -r.hms()
            else:
                self.dst_off = self.std_off + 3600
        if self.dst_name:
            if not r.take(","):
                # no rule given: the POSIX default is US rules
                self.start, self.end = ("M", 3, 2, 0, 7200), ("M", 11, 1, 0, 7200)
            else:
                self.start = self._date(r)
                if not r.take(","):
                    raise ValueError("missing end rule in %r" % rule)
                self.end = self._date(r)
        if r.peek():
            raise ValueError("unexpected %r in %r" % (r.s[r.i:], rule))

    @staticmethod
    def _date(r):
        if r.take("M"):
            m = r.number()
            r.take(".")
            w = r.number()
            r.take(".")
            d = r.number()
            spec = ("M", m, w, d)
        elif r.take("J"):
            spec = ("J", r.number())
        else:
            spec = ("N", r.number())
        at = r.hms() if r.take("/") else 7200
        return spec + (at,)

    @staticmethod
    def _local_day(spec, y):
        """(month, day) of a transition rule in year y."""
        if spec[0] == "M":
            _, m, w, d = spec[:4]
            first = _weekday(y, m, 1)
            day = 1 + (d - first) % 7 + (w - 1) * 7
            while day > _days_in_month(y, m):
                day -= 7            # week 5 means "the last one"
            return m, day
        n = spec[1]
        if spec[0] == "J":          # 1..365, Feb 29 never counted
            if _is_leap(y) and n >= 60:
                n += 1
            n -= 1
        else:                       # 0..365, Feb 29 counted
            pass
        t = gmtime(utc_mktime(y, 1, 1) + n * 86400)
        return t[1], t[2]

    def _transition_utc(self, spec, y, offset_before):
        m, d = self._local_day(spec, y)
        return utc_mktime(y, m, d) + spec[-1] - offset_before

    def offset(self, utc):
        """(seconds east of UTC, abbreviation, is_dst) at a UTC instant."""
        if not self.start:
            return self.std_off, self.std_name, False
        y = gmtime(utc + self.std_off)[0]
        start = self._transition_utc(self.start, y, self.std_off)
        end = self._transition_utc(self.end, y, self.dst_off)
        if start < end:
            dst = start <= utc < end
        else:                       # southern hemisphere: DST spans New Year
            dst = not (end <= utc < start)
        if dst:
            return self.dst_off, self.dst_name, True
        return self.std_off, self.std_name, False

    def local(self, utc):
        """Local time tuple (like gmtime) plus the abbreviation, e.g. "BST"."""
        off, name, _ = self.offset(utc)
        return gmtime(utc + off), name
