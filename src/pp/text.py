# Text helpers. The Presto's built-in vector font only has ASCII glyphs, so
# accented letters are folded to their plain forms ("Beyoncé" -> "Beyonce")
# and anything else unknown is dropped.

_FOLD = {}


def _add(plain, accented):
    for ch in accented:
        _FOLD[ch] = plain


_add("A", "ÀÁÂÃÄÅĀĂĄ")
_add("a", "àáâãäåāăą")
_add("AE", "Æ")
_add("ae", "æ")
_add("C", "ÇĆČ")
_add("c", "çćč")
_add("D", "ĎĐÐ")
_add("d", "ďđð")
_add("E", "ÈÉÊËĒĖĘĚ")
_add("e", "èéêëēėęě")
_add("G", "Ğ")
_add("g", "ğ")
_add("I", "ÌÍÎÏĪİ")
_add("i", "ìíîïīı")
_add("L", "Ł")
_add("l", "ł")
_add("N", "ÑŃŇ")
_add("n", "ñńň")
_add("O", "ÒÓÔÕÖØŌŐ")
_add("o", "òóôõöøōő")
_add("OE", "Œ")
_add("oe", "œ")
_add("R", "Ř")
_add("r", "ř")
_add("S", "ŚŠŞ")
_add("s", "śšş")
_add("ss", "ß")
_add("T", "ŤŢ")
_add("t", "ťţ")
_add("U", "ÙÚÛÜŪŮŰ")
_add("u", "ùúûüūůű")
_add("Y", "ÝŸ")
_add("y", "ýÿ")
_add("Z", "ŹŻŽ")
_add("z", "źżž")
_add("'", "‘’`´")
_add('"', "“”")
_add("-", "–—‐")
_add("...", "…")
_add(" ", " ")
_add("&", "＆")


def ascii(s):
    if not s:
        return ""
    out = []
    for ch in s:
        if ord(ch) < 128:
            if ch >= " ":
                out.append(ch)
        else:
            out.append(_FOLD.get(ch, ""))
    return "".join(out).strip()


def fit(display, s, max_w, scale):
    """`s` (already ASCII) cut down with "..." so it fits in max_w pixels."""
    if display.measure_text(s, scale) <= max_w:
        return s
    lo, hi = 0, len(s)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if display.measure_text(s[:mid].rstrip() + "...", scale) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return s[:lo].rstrip() + "..."


def clock(ms):
    s = max(0, int(ms // 1000))
    return "%d:%02d" % (s // 60, s % 60)
