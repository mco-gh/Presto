"""Run Presto on the desktop against a pretend Spotify account and save
screenshots of each screen to sim/out/. Needs Pillow:

    python3 -m pip install pillow
    python3 sim/run.py

It drives the real app code (src/pp) with scripted taps and drags, and
checks that each one sent the expected Spotify command.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from fakes import Presto, jpegdec  # noqa: E402
from fake_spotify import FakeSpotify  # noqa: E402
from pp.app import App  # noqa: E402
from pp.compat import sleep_ms  # noqa: E402

OUT = os.path.join(HERE, "out")


class Sim:
    def __init__(self):
        self.presto = Presto()
        self.sp = FakeSpotify()
        self.app = App(self.presto, self.sp, jpegdec)

    def settle(self, steps=120):
        """Let queued commands and background loading (lists, thumbnails,
        art) finish. Background work waits until touches have been idle for
        a moment, so this lets real time pass too."""
        from pp.app import IDLE_MS
        from pp.compat import ticks_ms
        start = ticks_ms()
        n = 0
        while n < steps or ticks_ms() - start < IDLE_MS + 300:
            self.app.step()
            n += 1
        self.app.next_poll += 10 ** 9   # no surprise polls mid-script

    def tap(self, x, y, settle=True):
        t = self.presto.touch
        t.x, t.y, t.state = x, y, True
        self.app.step()
        t.state = False
        self.app.step()
        if settle:
            self.settle()

    def drag(self, x, y0, y1, steps=8, settle=True):
        t = self.presto.touch
        t.x, t.y, t.state = x, y0, True
        self.app.step()
        for i in range(1, steps + 1):
            t.y = y0 + (y1 - y0) * i // steps
            sleep_ms(5)
            self.app.step()
        sleep_ms(120)   # finger stops before lifting: no fling
        self.app.step()
        t.state = False
        self.app.step()
        if settle:
            self.settle()

    def shot(self, name):
        path = os.path.join(OUT, name + ".png")
        self.presto.save(path)
        print("saved", os.path.relpath(path))

    def last_call(self):
        return self.sp.calls[-1] if self.sp.calls else None


def main():
    s = Sim()
    s.settle(200)
    s.shot("1-liked")

    s.drag(240, 360, 140)
    assert s.app.lists["liked"].scroll > 100, "drag should scroll the list"
    s.shot("2-liked-scrolled")

    # tap the second visible row: plays that song within the Liked window
    s.tap(240, 64 + 80 + 40)
    call = s.last_call()
    assert call[0] == "play" and call[2], call
    s.app.next_poll = 0
    s.settle(20)
    s.shot("3-liked-playing")

    s.tap(240, 32)  # Playlists tab
    assert s.app.screen == "playlists"
    s.shot("4-playlists")

    s.tap(240, 64 + 40)  # first playlist
    assert s.app.screen == "playlist"
    s.settle()
    s.shot("5-playlist")
    s.tap(440, 32)  # big green Play
    assert s.last_call()[0] == "play" and s.last_call()[1] == "spotify:playlist:0", s.last_call()

    s.tap(30, 32)  # back
    assert s.app.screen == "playlists"
    s.drag(240, 380, 100)
    s.tap(240, 64 + 7 * 80 + 40 - int(s.app.lists["playlists"].scroll))  # Discover Weekly: not yours
    assert s.app.playlist["name"] == "Discover Weekly", s.app.playlist["name"]
    s.settle()
    s.shot("6-playlist-not-owned")
    s.tap(30, 32)

    s.tap(400, 32)  # Devices tab
    s.settle()
    s.shot("7-devices")
    s.tap(240, 64 + 80 + 40)  # Kitchen
    assert s.last_call() == ("transfer", "d2"), s.last_call()
    s.settle()
    s.shot("8-devices-moved")

    s.tap(200, 444)  # mini player -> now playing
    s.app.next_poll = 0
    s.settle()
    assert s.app.screen == "now"
    s.shot("9-now-controls")

    s.tap(240, 444)  # pause
    assert s.last_call() == ("pause",), s.last_call()
    s.tap(48, 442)   # shuffle
    s.tap(432, 442)  # repeat
    s.tap(360, 32)   # volume up
    assert s.last_call()[0] == "volume", s.last_call()
    s.tap(24 + (480 - 48) // 2, 384)  # seek to the middle
    assert s.last_call()[0] == "seek", s.last_call()
    s.settle()
    s.shot("10-now-paused-shuffle-repeat")

    s.tap(240, 160)  # tap art: hide controls
    assert not s.app.controls
    s.shot("11-now-art-only")

    s.tap(240, 160)
    s.drag(240, 120, 320)  # swipe down: back to library
    assert s.app.screen != "now", s.app.screen

    # no device anywhere -> toast
    s.sp.play = lambda *a, **k: (_ for _ in ()).throw(__import__("pp.spotify").spotify.SpotifyError(404, "No active device found", "NO_ACTIVE_DEVICE"))
    s.sp.devices = lambda: []
    s.tap(30, 32)  # Liked tab
    s.tap(240, 64 + 40)
    assert s.app.screen == "devices" and s.app.toast, (s.app.screen, s.app.toast)
    s.app.step()
    s.shot("12-no-device-toast")
    print("all checks passed")


if __name__ == "__main__":
    main()
