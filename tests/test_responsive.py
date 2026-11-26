"""Responsiveness: taps update the screen before any network call, failed
commands are undone, and the keep-alive HTTP client parses responses."""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from pp import http  # noqa: E402
from pp.app import App  # noqa: E402
from pp.spotify import SpotifyError  # noqa: E402


# ---------------------------------------------------------------- app

class Display:
    def __getattr__(self, name):
        return lambda *a, **k: None

    def create_pen(self, r, g, b):
        return (r, g, b)

    def measure_text(self, t, scale=1, spacing=1):
        return int(len(t) * 19 * scale)


class Touch:
    x = y = 0
    state = False

    def poll(self):
        pass


class Presto:
    def __init__(self):
        self.display = Display()
        self.touch = Touch()
        self.frames = 0

    def update(self):
        self.frames += 1

    def auto_ambient_leds(self, on):
        pass

    def set_led_rgb(self, *a):
        pass


class Jpeg:
    JPEG_SCALE_FULL, JPEG_SCALE_HALF, JPEG_SCALE_QUARTER, JPEG_SCALE_EIGHTH = 0, 1, 2, 3

    class JPEG:
        def __init__(self, d):
            pass


def track(i):
    return {"uri": "spotify:track:%d" % i, "id": str(i), "name": "Song %d" % i, "artist": "A",
            "album": "", "images": [], "ms": 200000}


class Spotify:
    device_id = None

    def __init__(self):
        self.log = []          # (call, frames drawn when it was made)
        self.presto = None
        self.fail = False

    def liked(self, off=0, limit=30):
        return [track(i) for i in range(5)], False, 5

    def state(self):
        return {"track": track(1), "playing": True, "progress": 0, "shuffle": False, "repeat": "off",
                "device": {"id": "d", "name": "Mac", "type": "Computer", "active": True,
                           "volume": 50, "can_volume": True}, "context": None, "at": 0}

    def _cmd(self, name):
        def f(*a, **k):
            self.log.append((name, self.presto.frames))
            if self.fail:
                raise SpotifyError(502, "Bad gateway")
        return f

    def __getattr__(self, name):
        return self._cmd(name)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.p = Presto()
        self.sp = Spotify()
        self.sp.presto = self.p
        self.app = App(self.p, self.sp, Jpeg)
        for _ in range(5):
            self.app.step()
        self.app.poll()
        self.app.open_now()
        self.app.step()

    def tap(self, x, y):
        t = self.p.touch
        t.x, t.y, t.state = x, y, True
        self.app.step()
        t.state = False
        self.app.step()          # the tap itself: state flips, frame drawn

    def test_pause_draws_before_it_calls_spotify(self):
        frames = self.p.frames
        self.tap(240, 442)
        self.assertFalse(self.app.state["playing"])     # already shown as paused
        self.assertGreater(self.p.frames, frames)       # ...and drawn
        self.assertEqual(self.sp.log, [])               # but nothing sent yet
        self.app.step()
        self.assertEqual(self.sp.log[0][0], "pause")
        self.assertGreater(self.sp.log[0][1], frames)   # sent after that frame

    def test_failed_command_is_undone(self):
        self.sp.fail = True
        self.tap(48, 442)                                # shuffle
        self.assertTrue(self.app.state["shuffle"])
        self.app.step()
        self.assertFalse(self.app.state["shuffle"])
        self.assertTrue(self.app.toast)

    def test_rapid_volume_taps_send_one_command(self):
        for _ in range(4):
            self.tap(360, 32)
        self.assertEqual(self.app.state["device"]["volume"], 90)
        self.app.step()
        self.app.step()
        self.assertEqual([c for c, _ in self.sp.log], ["volume"])

    def test_no_network_while_touching(self):
        self.app.next_poll = 0
        self.app.actions = []
        t = self.p.touch
        t.x, t.y, t.state = 240, 160, True
        calls = []
        self.sp.state = lambda: calls.append(1)
        for _ in range(20):
            self.app.step()
        self.assertEqual(calls, [])


# ---------------------------------------------------------------- http

class FakeSock:
    """MicroPython-style TLS socket: write/readline/readinto/read."""

    def __init__(self, data):
        self.r = io.BytesIO(data)
        self.sent = b""
        self.closed = False

    def write(self, b):
        self.sent += b

    def readline(self):
        return self.r.readline()

    def readinto(self, mv):
        return self.r.readinto(mv)

    def read(self, n):
        return self.r.read(n)

    def close(self):
        self.closed = True


class HttpTests(unittest.TestCase):
    def conn(self, data):
        c = http.Conn("api.spotify.com")
        c.sock = FakeSock(data)
        c.used_at = http.ticks_ms()
        return c

    def test_content_length_then_chunked_on_one_socket(self):
        c = self.conn(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"
                      b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                      b"4\r\nwiki\r\n6;x=y\r\npedia \r\n0\r\n\r\n")
        self.assertEqual(c.request("GET", "/a"), (200, b"hello"))
        self.assertEqual(c.request("GET", "/b"), (200, b"wikipedia "))
        self.assertIn(b"GET /a HTTP/1.1\r\nHost: api.spotify.com\r\n", c.sock.sent)

    def test_put_sends_content_length(self):
        c = self.conn(b"HTTP/1.1 204 No Content\r\n\r\n")
        self.assertEqual(c.request("PUT", "/me/player/pause", "{}"), (204, b""))
        self.assertIn(b"Content-Length: 2\r\n\r\n{}", c.sock.sent)

    def test_connection_close_drops_socket(self):
        c = self.conn(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 2\r\n\r\nok")
        self.assertEqual(c.request("GET", "/"), (200, b"ok"))
        self.assertIsNone(c.sock)

    def test_stale_socket_reconnects_once(self):
        c = self.conn(b"")            # server closed it while idle
        fresh = FakeSock(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi")

        def connect():
            c.sock = fresh
        c._connect = connect
        self.assertEqual(c.request("GET", "/"), (200, b"hi"))

    def test_pool_splits_hosts(self):
        p = http.Pool()
        seen = []

        class C:
            def __init__(self, host):
                self.host = host

            def request(self, m, path, body, headers):
                seen.append((self.host, path))
                return 200, b""
        http_conn = http.Conn
        http.Conn = C
        try:
            p.request("GET", "https://i.scdn.co/image/abc")
            p.request("GET", "https://api.spotify.com/v1/me?x=1")
        finally:
            http.Conn = http_conn
        self.assertEqual(seen, [("i.scdn.co", "/image/abc"), ("api.spotify.com", "/v1/me?x=1")])


if __name__ == "__main__":
    unittest.main()
