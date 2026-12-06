"""Desktop tests for the MicroPython code (python3 -m unittest discover tests)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from pp import spotify as S  # noqa: E402
from pp.gesture import Gesture  # noqa: E402
from pp.text import ascii, clock  # noqa: E402


class Resp:
    def __init__(self, status, body=None):
        self.status = status
        self.content = json.dumps(body).encode() if body is not None else b""


class FakeTransport:
    """Stands in for pp.http.Pool: request() -> (status, body bytes)."""
    def __init__(self):
        self.sent = []
        self.replies = []

    def request(self, method, url, body=None, headers=None):
        self.sent.append((method, url, body, dict(headers or {})))
        r = self.replies.pop(0) if self.replies else Resp(204)
        return r.status, r.content


def client(tmp=None):
    fake = FakeTransport()
    S.transport = fake
    fake.replies.append(Resp(200, {"access_token": "AT", "expires_in": 3600}))
    sp = S.Spotify("cid", "secret", "RT", token_file=tmp)
    return sp, fake


class SpotifyTests(unittest.TestCase):
    def test_refresh_then_bearer(self):
        sp, fake = client()
        fake.replies.append(Resp(200, {"devices": [{"id": "d", "name": "Kitchen", "type": "Speaker",
                                                     "is_active": True, "volume_percent": 30}]}))
        devs = sp.devices()
        self.assertEqual(devs[0]["name"], "Kitchen")
        method, url, body, _ = fake.sent[0]
        self.assertEqual(url, S.TOKEN_URL)
        self.assertIn("grant_type=refresh_token", body)
        self.assertIn("refresh_token=RT", body)
        self.assertEqual(fake.sent[1][3]["Authorization"], "Bearer AT")

    def test_put_always_has_a_body(self):
        sp, fake = client()
        fake.replies.append(Resp(204))
        sp.pause()
        method, url, data, headers = fake.sent[-1]
        self.assertEqual((method, data), ("PUT", "{}"))

    def test_commands_target_device(self):
        sp, fake = client()
        sp.device_id = "abc"
        fake.replies.append(Resp(204))
        sp.seek(1234)
        url = fake.sent[-1][1]
        self.assertTrue(url.startswith("https://api.spotify.com/v1/me/player/seek?"))
        self.assertIn("position_ms=1234", url)
        self.assertIn("device_id=abc", url)

    def test_play_body(self):
        sp, fake = client()
        fake.replies.append(Resp(204))
        sp.play(context_uri="spotify:playlist:1", offset={"uri": "spotify:track:9"})
        body = json.loads(fake.sent[-1][2])
        self.assertEqual(body, {"context_uri": "spotify:playlist:1", "offset": {"uri": "spotify:track:9"}})

    def test_expired_token_retries_once(self):
        sp, fake = client()
        fake.replies += [Resp(401, {"error": {"status": 401, "message": "The access token expired"}}),
                         Resp(200, {"access_token": "AT2", "expires_in": 3600}),
                         Resp(204)]
        sp.next()
        self.assertEqual(fake.sent[-1][3]["Authorization"], "Bearer AT2")

    def test_error_reason(self):
        sp, fake = client()
        fake.replies.append(Resp(404, {"error": {"status": 404, "message": "Player command failed: No active device found",
                                                  "reason": "NO_ACTIVE_DEVICE"}}))
        with self.assertRaises(S.SpotifyError) as cm:
            sp.resume()
        self.assertEqual((cm.exception.status, cm.exception.reason), (404, "NO_ACTIVE_DEVICE"))

    def test_playlist_items_new_shape(self):
        # Feb 2026: /playlists/{id}/items, each entry's object is under "item"
        sp, fake = client()
        fake.replies.append(Resp(200, {"items": [{"item": {
            "uri": "spotify:track:1", "id": "1", "name": "Café", "type": "track", "duration_ms": 1000,
            "artists": [{"name": "A"}, {"name": "B"}],
            "album": {"name": "Alb", "images": [{"url": "big", "width": 640}, {"url": "small", "width": 64}]}}}],
            "next": None, "total": 1}))
        items, more, total = sp.playlist_items("pl")
        self.assertIn("/playlists/pl/items?", fake.sent[-1][1])
        self.assertEqual(items[0]["artist"], "A, B")
        self.assertEqual(items[0]["images"][0], (64, "small"))
        self.assertFalse(more)

    def test_playlist_counts_old_and_new(self):
        self.assertEqual(S.playlist({"uri": "u", "id": "i", "items": {"total": 5}})["count"], 5)
        self.assertEqual(S.playlist({"uri": "u", "id": "i", "tracks": {"total": 7}})["count"], 7)

    def test_rotated_refresh_token_not_written_by_default(self):
        # firmware v2.0.0 freezes on flash writes (pimoroni/presto#121)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tokens.json")
            fake = FakeTransport()
            S.transport = fake
            fake.replies.append(Resp(200, {"access_token": "AT", "expires_in": 3600, "refresh_token": "RT2"}))
            sp = S.Spotify("cid", "secret", "RT", token_file=path)
            sp.refresh()
            self.assertEqual(sp.refresh_token, "RT2")       # used for this session
            self.assertFalse(os.path.exists(path))

    def test_rotated_refresh_token_is_saved(self):
        from pp import compat
        compat.CAN_WRITE_FLASH = True
        self.addCleanup(setattr, compat, "CAN_WRITE_FLASH", False)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tokens.json")
            fake = FakeTransport()
            S.transport = fake
            fake.replies.append(Resp(200, {"access_token": "AT", "expires_in": 3600, "refresh_token": "RT2"}))
            sp = S.Spotify("cid", "secret", "RT", token_file=path)
            sp.refresh()
            sp2 = S.Spotify("cid", "secret", "RT", token_file=path)
            self.assertEqual(sp2.refresh_token, "RT2")

    def test_image_for(self):
        imgs = [(64, "s"), (300, "m"), (640, "l")]
        self.assertEqual(S.image_for(imgs, 64)[1], "s")
        self.assertEqual(S.image_for(imgs, 480)[1], "l")
        self.assertEqual(S.image_for([(60, "x")], 480)[1], "x")
        self.assertIsNone(S.image_for([], 64))


class TextTests(unittest.TestCase):
    def test_ascii(self):
        self.assertEqual(ascii("Beyoncé – Sigur Rós"), "Beyonce - Sigur Ros")
        self.assertEqual(ascii("日本 Song"), "Song")
        self.assertEqual(clock(61500), "1:01")


class GestureTests(unittest.TestCase):
    def test_tap(self):
        g = Gesture()
        self.assertEqual(g.update(True, 10, 10, 0), [("press", 10, 10)])
        self.assertEqual(g.update(True, 12, 11, 50), [])
        self.assertEqual(g.update(False, 12, 11, 90), [("tap", 10, 10)])

    def test_drag_is_not_a_tap(self):
        g = Gesture()
        g.update(True, 100, 300, 0)
        ev = g.update(True, 100, 250, 16)
        self.assertEqual(ev, [("drag", -50)])
        ev = g.update(False, 100, 250, 30)
        self.assertEqual(ev[0][0], "release")
        self.assertEqual(ev[0][3], -50)

    def test_sideways_drag_reports_moves(self):
        g = Gesture()
        g.update(True, 100, 300, 0)
        g.update(True, 130, 300, 16)                 # past the slop, sideways
        ev = g.update(True, 160, 301, 32)
        self.assertEqual(ev, [("drag", 1)])
        ev = g.update(True, 190, 301, 48)
        self.assertEqual(ev, [("drag", 0)])          # pure sideways move still reported
        self.assertEqual(g.x, 190)

    def test_long_press(self):
        g = Gesture()
        g.update(True, 5, 5, 0)
        self.assertEqual(g.update(True, 5, 5, 700), [("long", 5, 5)])
        self.assertEqual(g.update(False, 5, 5, 800), [])


if __name__ == "__main__":
    unittest.main()
