"""A pretend Spotify account for the simulator: made-up songs, playlists and
devices, with generated cover art, behind the same methods as pp.spotify.Spotify."""
import io
import random

from PIL import Image, ImageDraw

from pp.spotify import SpotifyError
from pp.compat import ticks_ms

WORDS = ("Midnight Static Golden Hours Paper Moons Velvet Signal Lantern Harbor Glass Orchard "
         "Neon River Slow Motion Summer Rain Ghost Coast Silver Line Wildfire Echo Valley "
         "Northern Drift Satellite Hearts Low Tide Copper Sky Afterglow Blue Hour").split()
ARTISTS = ["The Paper Kites Club", "Luna Verde", "Static Harbor", "Mira & The Owls", "Beyoncé Tribute Band",
           "Sigur Röss Ensemble", "Kofi Lane", "Night Driver", "The Glass Orchard", "Ana Müller"]


def _name(rng, n):
    return " ".join(rng.choice(WORDS) for _ in range(n))


def _art_url(seed):
    return [{"width": 640, "url": "sim://art/%d/640" % seed},
            {"width": 300, "url": "sim://art/%d/300" % seed},
            {"width": 64, "url": "sim://art/%d/64" % seed}]


def art_jpeg(seed, size):
    rng = random.Random(seed)
    a = tuple(rng.randrange(40, 230) for _ in range(3))
    b = tuple(rng.randrange(10, 200) for _ in range(3))
    img = Image.new("RGB", (size, size), a)
    d = ImageDraw.Draw(img)
    for i in range(size):
        t = i / size
        d.line((0, i, size, i), fill=tuple(int(a[k] * (1 - t) + b[k] * t) for k in range(3)))
    for _ in range(rng.randrange(2, 5)):
        c = tuple(rng.randrange(0, 256) for _ in range(3))
        r = rng.randrange(size // 8, size // 2)
        x, y = rng.randrange(size), rng.randrange(size)
        if rng.random() < .5:
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)
        else:
            d.rectangle((x - r, y - r // 3, x + r, y + r // 3), fill=c)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


class FakeSpotify:
    def __init__(self, seed=7):
        rng = random.Random(seed)
        self.device_id = None
        self.calls = []
        self.tracks = []
        for i in range(57):
            self.tracks.append({
                "uri": "spotify:track:%d" % i, "id": str(i),
                "name": _name(rng, rng.choice((1, 2, 2, 3, 5))),
                "artist": rng.choice(ARTISTS), "album": _name(rng, 2),
                "images": [(64, "sim://art/%d/64" % i), (300, "sim://art/%d/300" % i),
                           (640, "sim://art/%d/640" % i)],
                "ms": rng.randrange(130, 330) * 1000,
            })
        self.lists = []
        for i in range(9):
            n = rng.randrange(8, 40)
            self.lists.append({
                "uri": "spotify:playlist:%d" % i, "id": "p%d" % i,
                "name": ["Road Trip", "Sunday Morning Coffee", "Focus Flow", "90s Mixtape",
                         "Cooking Dinner", "Late Night Jazz Experiments For Rainy Evenings",
                         "Running 160 BPM", "Discover Weekly", "Release Radar"][i],
                "owner": "Marc" if i < 7 else "Spotify",
                "count": n,
                "images": [(60, "sim://art/%d/64" % (100 + i)), (300, "sim://art/%d/300" % (100 + i))],
                "_tracks": rng.sample(self.tracks, min(n, len(self.tracks))),
            })
        self.devs = [
            {"id": "d1", "name": "Marc's MacBook Pro", "type": "Computer", "active": True, "volume": 62, "can_volume": True},
            {"id": "d2", "name": "Kitchen", "type": "Speaker", "active": False, "volume": 35, "can_volume": True},
            {"id": "d3", "name": "Pixel 9", "type": "Smartphone", "active": False, "volume": 80, "can_volume": True},
        ]
        self.queue = self.tracks[:]
        self.index = 3
        self.playing = True
        self.progress = 74000
        self.at = ticks_ms()
        self.shuffle_on = False
        self.repeat_mode = "off"
        self.active = "d1"

    # library
    def liked(self, offset=0, limit=30):
        self.calls.append(("liked", offset))
        page = [dict(t) for t in self.tracks[offset:offset + limit]]
        return page, offset + limit < len(self.tracks), len(self.tracks)

    def playlists(self, offset=0, limit=30):
        self.calls.append(("playlists", offset))
        page = [{k: v for k, v in p.items() if k != "_tracks"} for p in self.lists[offset:offset + limit]]
        return page, offset + limit < len(self.lists), len(self.lists)

    def playlist_items(self, pid, offset=0, limit=30):
        self.calls.append(("items", pid, offset))
        p = [p for p in self.lists if p["id"] == pid][0]
        if p["owner"] != "Marc":
            raise SpotifyError(403, "Forbidden")
        t = p["_tracks"]
        return [dict(x) for x in t[offset:offset + limit]], offset + limit < len(t), len(t)

    def devices(self):
        return [dict(d, active=(d["id"] == self.active)) for d in self.devs]

    def get_bytes(self, url):
        seed, size = url.split("/")[-2:]
        return art_jpeg(int(seed), int(size))

    # player
    def _now(self):
        p = self.progress
        if self.playing:
            p += ticks_ms() - self.at
        return p

    def state(self):
        dev = [d for d in self.devs if d["id"] == self.active][0]
        return {"track": dict(self.queue[self.index]), "playing": self.playing, "progress": self._now(),
                "shuffle": self.shuffle_on, "repeat": self.repeat_mode, "device": dict(dev, active=True),
                "context": None, "at": ticks_ms()}

    def play(self, context_uri=None, uris=None, offset=None, position_ms=None):
        self.calls.append(("play", context_uri, uris and len(uris), offset))
        if context_uri:
            p = [p for p in self.lists if p["uri"] == context_uri][0]
            self.queue = p["_tracks"]
        elif uris:
            by = {t["uri"]: t for t in self.tracks}
            self.queue = [by[u] for u in uris]
        self.index = 0
        if offset and "position" in offset:
            self.index = offset["position"]
        elif offset and "uri" in offset:
            self.index = [t["uri"] for t in self.queue].index(offset["uri"])
        self.progress, self.at, self.playing = 0, ticks_ms(), True

    def resume(self):
        self.calls.append(("resume",))
        self.progress, self.at, self.playing = self._now(), ticks_ms(), True

    def pause(self):
        self.calls.append(("pause",))
        self.progress, self.playing = self._now(), False

    def next(self):
        self.calls.append(("next",))
        self.index = (self.index + 1) % len(self.queue)
        self.progress, self.at = 0, ticks_ms()

    def previous(self):
        self.calls.append(("previous",))
        self.index = max(0, self.index - 1)
        self.progress, self.at = 0, ticks_ms()

    def seek(self, ms):
        self.calls.append(("seek", ms))
        self.progress, self.at = ms, ticks_ms()

    def volume(self, pct):
        self.calls.append(("volume", pct))
        for d in self.devs:
            if d["id"] == self.active:
                d["volume"] = pct

    def shuffle(self, on):
        self.calls.append(("shuffle", on))
        self.shuffle_on = on

    def repeat(self, mode):
        self.calls.append(("repeat", mode))
        self.repeat_mode = mode

    def transfer(self, device_id, play=True):
        self.calls.append(("transfer", device_id))
        self.active = device_id
        self.device_id = device_id
