# A small Spotify Web API client for MicroPython.
#
# Only what Presto needs: your Liked Songs, your playlists, devices and
# the player (Spotify Connect). Written against the API as it stands after
# Spotify's February 2026 changes (playlist tracks moved to /playlists/{id}/items).

from pp import compat
from pp.compat import json, collect, ticks_ms, ticks_diff

transport = None   # set to pp.http.Pool() on first use; tests swap in a fake


def _transport():
    global transport
    if transport is None:
        from pp.http import Pool
        transport = Pool()
    return transport

API = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
TOKEN_FILE = "tokens.json"


class SpotifyError(Exception):
    def __init__(self, status, message, reason=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.reason = reason


def _form(fields):
    out = []
    for k, v in fields.items():
        s = str(v)
        enc = ""
        for ch in s:
            if ch.isalpha() or ch.isdigit() or ch in "-_.~":
                enc += ch
            else:
                for b in ch.encode():
                    enc += "%%%02X" % b
        out.append(k + "=" + enc)
    return "&".join(out)


def _query(params):
    if not params:
        return ""
    return "?" + _form(params)


# ---- shaping API objects into the small dicts the UI uses ----

def _images(images):
    """[(size, url)] smallest first. Playlist images may have no width."""
    out = []
    for im in images or ():
        out.append((im.get("width") or 640, im["url"]))
    out.sort(key=lambda p: p[0])
    return out


def image_for(images, want):
    """The smallest image at least `want` px, else the largest there is."""
    if not images:
        return None
    for size, url in images:
        if size >= want:
            return size, url
    return images[-1]


def track(obj):
    if not obj or not obj.get("uri"):
        return None
    album = obj.get("album") or {}
    artists = obj.get("artists") or ()
    if obj.get("type") == "episode":
        artist = (obj.get("show") or {}).get("name", "")
        images = obj.get("images") or (obj.get("show") or {}).get("images")
    else:
        artist = ", ".join(a.get("name", "") for a in artists)
        images = album.get("images")
    return {
        "uri": obj["uri"],
        "id": obj.get("id"),
        "name": obj.get("name") or "",
        "artist": artist,
        "album": album.get("name", ""),
        "images": _images(images),
        "ms": obj.get("duration_ms") or 0,
    }


def playlist(obj):
    items = obj.get("items") if isinstance(obj.get("items"), dict) else obj.get("tracks")
    return {
        "uri": obj["uri"],
        "id": obj["id"],
        "name": obj.get("name") or "",
        "owner": (obj.get("owner") or {}).get("display_name") or "",
        "count": (items or {}).get("total"),
        "images": _images(obj.get("images")),
    }


def device(obj):
    return {
        "id": obj.get("id"),
        "name": obj.get("name") or "",
        "type": obj.get("type") or "",
        "active": bool(obj.get("is_active")),
        "volume": obj.get("volume_percent"),
        "can_volume": obj.get("supports_volume", True),
    }


def playback(obj):
    """GET /me/player -> a flat dict, or None when nothing is playing anywhere."""
    if not obj:
        return None
    dev = device(obj.get("device") or {})
    return {
        "track": track(obj.get("item")),
        "playing": bool(obj.get("is_playing")),
        "progress": obj.get("progress_ms") or 0,
        "shuffle": bool(obj.get("shuffle_state")),
        "repeat": obj.get("repeat_state") or "off",
        "device": dev,
        "context": (obj.get("context") or {}).get("uri"),
        "at": ticks_ms(),
    }


class Spotify:
    def __init__(self, client_id, client_secret, refresh_token, device_id=None, token_file=TOKEN_FILE):
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.device_id = device_id or None
        self.token_file = token_file
        self.access_token = None
        self.expires_at = 0
        self._load_saved_refresh_token()

    # ---- auth ----

    def _load_saved_refresh_token(self):
        # Spotify sometimes rotates the refresh token; the newest one is kept
        # on the Presto's flash so a reboot doesn't need a fresh sign-in.
        if not self.token_file:
            return
        try:
            with open(self.token_file) as f:
                saved = json.load(f)
            if saved.get("client_id") == self.client_id and saved.get("refresh_token"):
                self.refresh_token = saved["refresh_token"]
        except (OSError, ValueError):
            pass

    def _save_refresh_token(self):
        # Spotify rarely sends a new refresh token for this kind of sign-in;
        # if it does, it's used until the next restart. Saving it to flash
        # waits for fixed firmware (see compat.CAN_WRITE_FLASH).
        if not self.token_file or not compat.CAN_WRITE_FLASH:
            return
        try:
            with open(self.token_file, "w") as f:
                json.dump({"client_id": self.client_id, "refresh_token": self.refresh_token}, f)
        except OSError:
            pass

    def refresh(self):
        body = _form({
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        })
        status, content = _transport().request(
            "POST", TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"})
        try:
            data = json.loads(content)
        except ValueError:
            data = {}
        if status != 200 or "access_token" not in data:
            raise SpotifyError(status, data.get("error_description") or data.get("error") or "Sign-in failed",
                               data.get("error"))
        self.access_token = data["access_token"]
        self.expires_at = ticks_ms() + (int(data.get("expires_in", 3600)) - 60) * 1000
        if data.get("refresh_token") and data["refresh_token"] != self.refresh_token:
            self.refresh_token = data["refresh_token"]
            self._save_refresh_token()

    def _token(self):
        if not self.access_token or ticks_diff(self.expires_at, ticks_ms()) <= 0:
            self.refresh()
        return self.access_token

    # ---- HTTP ----

    def request(self, method, path, params=None, body=None, device=False, _retry=True):
        if device and self.device_id:
            params = dict(params or {})
            params["device_id"] = self.device_id
        url = (path if path.startswith("http") else API + path) + _query(params)
        headers = {"Authorization": "Bearer " + self._token()}
        data = None
        if method in ("PUT", "POST"):
            data = json.dumps(body if body is not None else {})
            headers["Content-Type"] = "application/json"
        t0 = ticks_ms()
        status, content = _transport().request(method, url, data, headers)
        dt = ticks_diff(ticks_ms(), t0)
        if dt > 400:   # shows in Thonny's console: where any lag comes from
            print("slow Spotify call: %s %s %d ms" % (method, path, dt))
        if status == 401 and _retry:
            self.access_token = None
            return self.request(method, path, params, body, False, False)
        big = len(content) > 20000
        result = None
        if content:
            try:
                result = json.loads(content)
            except ValueError:
                result = None
        content = None
        if big:
            collect()
        if status >= 400:
            err = (result or {}).get("error") if isinstance(result, dict) else None
            if isinstance(err, dict):
                raise SpotifyError(status, err.get("message") or "Spotify error", err.get("reason"))
            raise SpotifyError(status, "Spotify error %d" % status)
        return result

    def get_bytes(self, url):
        status, data = _transport().request("GET", url)
        if status != 200:
            raise SpotifyError(status, "Image download failed")
        return data

    # ---- library ----

    def liked(self, offset=0, limit=30):
        page = self.request("GET", "/me/tracks", {"limit": limit, "offset": offset}) or {}
        items = [track(i.get("track")) for i in page.get("items", ())]
        return [t for t in items if t], page.get("next") is not None, page.get("total")

    def playlists(self, offset=0, limit=30):
        page = self.request("GET", "/me/playlists", {"limit": limit, "offset": offset}) or {}
        items = [playlist(p) for p in page.get("items", ()) if p]
        return items, page.get("next") is not None, page.get("total")

    def playlist_items(self, playlist_id, offset=0, limit=30):
        """Tracks in a playlist. Since Feb 2026 Spotify only lists tracks for
        playlists you own or collaborate on; for others this raises 403/404
        and the playlist can still be played as a whole."""
        page = self.request("GET", "/playlists/%s/items" % playlist_id,
                            {"limit": limit, "offset": offset, "additional_types": "track,episode"}) or {}
        out = []
        for i in page.get("items", ()):
            t = track(i.get("item") or i.get("track"))
            if t:
                out.append(t)
        return out, page.get("next") is not None, page.get("total")

    def devices(self):
        data = self.request("GET", "/me/player/devices") or {}
        return [device(d) for d in data.get("devices", ())]

    # ---- player ----

    def state(self):
        return playback(self.request("GET", "/me/player", {"additional_types": "track,episode"}))

    def play(self, context_uri=None, uris=None, offset=None, position_ms=None):
        body = {}
        if context_uri:
            body["context_uri"] = context_uri
        if uris:
            body["uris"] = uris
        if offset is not None:
            body["offset"] = offset
        if position_ms is not None:
            body["position_ms"] = position_ms
        self.request("PUT", "/me/player/play", body=body, device=True)

    def resume(self):
        self.request("PUT", "/me/player/play", device=True)

    def pause(self):
        self.request("PUT", "/me/player/pause", device=True)

    def next(self):
        self.request("POST", "/me/player/next", device=True)

    def previous(self):
        self.request("POST", "/me/player/previous", device=True)

    def seek(self, ms):
        self.request("PUT", "/me/player/seek", {"position_ms": int(ms)}, device=True)

    def volume(self, pct):
        self.request("PUT", "/me/player/volume", {"volume_percent": max(0, min(100, int(pct)))}, device=True)

    def shuffle(self, on):
        self.request("PUT", "/me/player/shuffle", {"state": "true" if on else "false"}, device=True)

    def repeat(self, mode):
        self.request("PUT", "/me/player/repeat", {"state": mode}, device=True)

    def transfer(self, device_id, play=True):
        self.request("PUT", "/me/player", body={"device_ids": [device_id], "play": play})
        self.device_id = device_id
