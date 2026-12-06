# Presto: browse your Spotify Liked Songs and playlists on a Pimoroni
# Presto and control whatever device Spotify is playing on.
#
# Screens
#   Library  tabs for Liked / Playlists / Devices, a scrolling list, and a
#            mini player along the bottom. Tap a song to play it, a playlist
#            to open it, a device to move playback there.
#   Playlist that playlist's songs, with Play and Shuffle buttons.
#   Now      full-screen album art; tap it for the controls (play/pause,
#            previous/next, seek bar, shuffle, repeat, volume, LEDs).
#            Swipe down (or tap the chevron) to go back to the library;
#            swipe left/right to skip.
#
# Drawing uses two layers: layer 0 holds the album art or the library, and
# layer 1 holds the overlay (controls, toasts). Pure black on layer 1 is
# transparent, so "black" text is drawn as (10, 10, 10).

from pp import icons
from pp.compat import ticks_ms, ticks_diff, sleep_ms, collect, report
from pp.gesture import Gesture
from pp.spotify import SpotifyError, image_for
from pp.text import ascii, fit, clock

W = H = 480
HEADER = 64
MINI = 72
LIST_TOP = HEADER
LIST_BOTTOM = H - MINI
LIST_H = LIST_BOTTOM - LIST_TOP
ROW = 80
THUMB = 64
PANEL_TOP = 272        # now-playing controls panel
SEEK_Y = 384
BUTTONS_Y = 440

POLL_NOW_MS = 4000
POLL_LIBRARY_MS = 8000
POLL_BACKOFF_MS = 15000
CONTROLS_HIDE_MS = 12000
TOAST_MS = 3500
IDLE_MS = 800          # background network work waits this long after a touch
GC_EVERY_MS = 10000    # tidy memory while idle, not mid-swipe
THUMB_CACHE_BYTES = 1500000

TABS = (("liked", "Liked"), ("playlists", "Playlists"), ("devices", "Devices"))


class Pager:
    """One scrolling list, loaded a page at a time as you scroll."""

    def __init__(self, fetch):
        self.fetch = fetch          # fetch(offset) -> (items, more, total)
        self.reset()

    def reset(self):
        self.items = []
        self.more = True
        self.loaded = False
        self.error = None
        self.total = None
        self.scroll = 0.0

    def wants_load(self):
        if self.error or not self.more:
            return False
        if not self.loaded:
            return True
        return self.scroll + LIST_H > len(self.items) * ROW - 3 * ROW

    def load(self):
        items, more, total = self.fetch(len(self.items))
        self.items.extend(items)
        self.more = more and bool(items)
        self.total = total
        self.loaded = True

    def max_scroll(self):
        return max(0, len(self.items) * ROW - LIST_H)


class App:
    def __init__(self, presto, spotify, jpegdec, default_device=None):
        self.presto = presto
        self.d = presto.display
        self.touch = presto.touch
        self.sp = spotify
        self.jpegdec = jpegdec
        self.jpeg = jpegdec.JPEG(self.d)
        self.default_device = default_device or None

        d = self.d
        self.BG = d.create_pen(18, 18, 18)
        self.PANEL = d.create_pen(40, 40, 40)
        self.PRESSED = d.create_pen(52, 52, 52)
        self.TEXT = d.create_pen(245, 245, 245)
        self.DIM = d.create_pen(167, 167, 167)
        self.GREEN = d.create_pen(30, 215, 96)
        self.INK = d.create_pen(10, 10, 10)          # "black" that isn't transparent
        self.CLEAR = d.create_pen(0, 0, 0)           # transparent on layer 1
        self.OVERLAY = d.create_pen(16, 16, 16)
        self.TOAST = d.create_pen(235, 235, 235)
        d.set_font("sans")

        self.gesture = Gesture()
        self.lists = {
            "liked": Pager(self.sp.liked),
            "playlists": Pager(self.sp.playlists),
            "devices": Pager(self._fetch_devices),
            "playlist": None,
        }
        self.screen = "liked"       # liked | playlists | devices | playlist | now
        self.tab = "liked"
        self.playlist = None

        self.state = None           # playback dict from Spotify, or None
        self.next_poll = 0
        self.poll_error = False

        self.thumbs = {}            # url -> jpeg bytes
        self.thumb_order = []
        self.thumb_bytes = 0
        self.thumb_failed = {}
        self.art = None             # (url, bytes) for the now-playing screen
        self.art_failed = None
        self.art_drawn = None       # url drawn on layer 0, None if layer 0 is the library

        self.controls = True
        self.controls_at = 0
        self.leds = True
        self.toast = None
        self.toast_until = 0
        self.pressed_row = None
        self.velocity = 0.0
        self.pull = 0.0
        self.swipe = 0
        self.last_tick = 0
        self.last_frame = 0
        self.last_touch = 0
        self.last_gc = 0
        self.actions = []           # queued Spotify commands: (fn, args, undo, key)

        self.dirty0 = True          # redraw layer 0 completely
        self.dirty_mini = False     # redraw just the mini player on layer 0
        self.dirty1 = True          # redraw the overlay layer

        presto.auto_ambient_leds(True)

    # ------------------------------------------------------------ main loop

    def run(self):
        while True:
            try:
                self.step()
            except Exception as e:   # keep going; say what went wrong
                print("app error:")
                report(e)
                self.show_toast("Something went wrong; see the console.")
                self.dirty0 = self.dirty1 = True
                sleep_ms(500)

    def step(self):
        now = ticks_ms()
        self.touch.poll()
        events = self.gesture.update(bool(self.touch.state), self.touch.x, self.touch.y, now)
        for ev in events:
            self.handle(ev, now)
        if events or self.gesture.down:
            self.last_touch = now

        # Never block on the network while a finger is down or the list is
        # still gliding. Queued commands go first (the screen already shows
        # their result); everything else waits until you've stopped touching.
        if not self.gesture.down:
            if self.velocity:
                self.coast(now)
            elif not (self.dirty0 or self.dirty1 or self.dirty_mini):
                if self.actions:
                    self.run_action()
                else:
                    self.background(now)
        self.last_frame = now

        self.timers(now)
        if self.dirty0 or self.dirty1 or self.dirty_mini:
            self.render()
        else:
            sleep_ms(8)

    def timers(self, now):
        if self.toast and ticks_diff(now, self.toast_until) >= 0:
            self.toast = None
            self.dirty1 = True
        if (self.screen == "now" and self.controls and self.state
                and ticks_diff(now, self.controls_at + CONTROLS_HIDE_MS) >= 0):
            self.controls = False
            self.dirty1 = True
        if ticks_diff(now, self.last_tick) >= 1000:
            self.last_tick = now
            if self.state and self.state["playing"]:
                if self.screen == "now":
                    self.dirty1 = True
                else:
                    self.dirty_mini = True

    # ------------------------------------------------------------ background work

    def background(self, now):
        """Do at most one slow (network) job, then go back to the touch loop."""
        idle = ticks_diff(now, self.last_touch)
        pager = self.pager()
        # a list you just opened loads straight away; the rest waits for a pause
        if pager and pager.wants_load() and (not pager.loaded or idle >= IDLE_MS // 2):
            try:
                pager.load()
            except SpotifyError as e:
                pager.error = self.playlist_error(e) if self.screen == "playlist" else self.describe(e)
            except OSError:
                pager.error = "Couldn't reach Spotify. Pull down to try again."
            self.dirty0 = True
            return

        if idle < IDLE_MS:
            return

        if ticks_diff(now, self.next_poll) >= 0:
            self.poll()
            return

        if idle > 2 * IDLE_MS and ticks_diff(now, self.last_gc) >= GC_EVERY_MS:
            self.last_gc = now
            collect()
            return

        track = self.state and self.state["track"]
        if self.screen == "now" and track:
            best = image_for(track["images"], 480)
            if best and (not self.art or self.art[0] != best[1]) and self.art_failed != best[1]:
                try:
                    self.art = (best[1], self.sp.get_bytes(best[1]))
                except (OSError, SpotifyError):
                    self.art_failed = best[1]
                self.dirty0 = True
                return

        if track and self.fetch_thumb(track["images"]):
            if self.screen != "now":
                self.dirty_mini = True
            return

        if pager and self.screen != "now":
            first = int(pager.scroll // ROW)
            for i in range(first, min(len(pager.items), first + LIST_H // ROW + 2)):
                if self.fetch_thumb(pager.items[i].get("images")):
                    self.dirty0 = True
                    return

    def fetch_thumb(self, images):
        """Download one missing thumbnail. True if it did any network work."""
        best = image_for(images, THUMB)
        if not best:
            return False
        url = best[1]
        if url in self.thumbs or self.thumb_failed.get(url, 0) >= 2:
            return False
        try:
            data = self.sp.get_bytes(url)
        except (OSError, SpotifyError):
            self.thumb_failed[url] = self.thumb_failed.get(url, 0) + 1
            return True
        self.thumbs[url] = data
        self.thumb_order.append(url)
        self.thumb_bytes += len(data)
        while self.thumb_bytes > THUMB_CACHE_BYTES and len(self.thumb_order) > 1:
            old = self.thumb_order.pop(0)
            self.thumb_bytes -= len(self.thumbs.pop(old, b""))
        return True

    def poll(self):
        before = self.state
        try:
            self.state = self.sp.state()
            self.poll_error = False
        except (SpotifyError, OSError) as e:
            self.poll_error = True
            self.next_poll = ticks_ms() + POLL_BACKOFF_MS
            if isinstance(e, SpotifyError) and e.status in (400, 401):
                self.show_toast(self.describe(e))
            return
        self.next_poll = ticks_ms() + (POLL_NOW_MS if self.screen == "now" else POLL_LIBRARY_MS)
        if self.state and self.state["device"]["id"]:
            # Send commands to whatever is actually playing, even if that
            # moved since last time (e.g. you started playing on your phone).
            self.sp.device_id = self.state["device"]["id"]
        old_uri = before and before["track"] and before["track"]["uri"]
        new_uri = self.state and self.state["track"] and self.state["track"]["uri"]
        if old_uri != new_uri:
            self.art_failed = None
            if self.screen in ("liked", "playlist"):
                self.dirty0 = True      # the playing song is highlighted
        if self.screen == "now":
            self.dirty1 = True
            if old_uri != new_uri:
                self.dirty0 = True
        else:
            self.dirty_mini = True

    def soon(self, ms=700):
        self.next_poll = ticks_ms() + ms

    def _fetch_devices(self, offset):
        devices = self.sp.devices()
        devices.sort(key=lambda d: (not d["active"], d["name"].lower()))
        return devices, False, len(devices)

    # ------------------------------------------------------------ Spotify actions

    def do(self, fn, args=(), undo=None, key=None):
        """Queue a player command. The caller has already updated the screen
        (optimistically); the network call runs on the next loop pass, after
        that change has been drawn, so a tap never waits on Spotify to show.
        `undo` puts the screen back if the command fails. A command with the
        same `key` as one still waiting replaces it (e.g. rapid volume taps)."""
        if key:
            self.actions = [a for a in self.actions if a[3] != key]
        self.actions.append((fn, args, undo, key))

    def run_action(self):
        fn, args, undo, key = self.actions.pop(0)
        ok = self._send(fn, args)
        if not ok and undo:
            undo()
            self.dirty0 = self.dirty1 = self.dirty_mini = True
        self.soon(900 if ok else 300)

    def _send(self, fn, args):
        """Run one command, recovering from "no active device"."""
        try:
            fn(*args)
            return True
        except SpotifyError as e:
            if e.status == 404 and self.pick_device():
                try:
                    fn(*args)
                    return True
                except SpotifyError as e2:
                    e = e2
                except OSError:
                    self.show_toast("Couldn't reach Spotify")
                    return False
            self.show_toast(self.describe(e))
            if e.status == 404:
                self.actions = []
                self.go_tab("devices")
        except OSError:
            self.show_toast("Couldn't reach Spotify")
        return False

    def pick_device(self):
        """Nothing is playing anywhere: choose a device to wake up."""
        try:
            devices = self.sp.devices()
        except (SpotifyError, OSError):
            return False
        if not devices:
            return False
        chosen = None
        for dv in devices:
            if dv["id"] == self.default_device:
                chosen = dv
        for dv in devices:
            if dv["active"] and not chosen:
                chosen = dv
        chosen = chosen or devices[0]
        if chosen["id"] == self.sp.device_id:
            return False   # already tried this one
        self.sp.device_id = chosen["id"]
        return True

    def describe(self, e):
        reason = getattr(e, "reason", None) or ""
        if e.status == 404:
            return "No Spotify device is on. Open Spotify on a phone, computer or speaker."
        if reason == "PREMIUM_REQUIRED" or (e.status == 403 and "remium" in (e.message or "")):
            return "Controlling playback needs Spotify Premium."
        if e.status == 403:
            return "Spotify won't allow that right now."
        if e.status == 429:
            return "Spotify says slow down. Try again in a moment."
        if e.status in (400, 401) and "refresh" in (e.message or "").lower():
            return "Spotify sign-in expired. Run tools/setup_spotify.py again."
        return ascii(e.message or "Spotify error")[:80]

    def playlist_error(self, e):
        if e.status in (403, 404):
            return "Spotify only lists songs in playlists you own or collaborate on. Tap Play to hear this one."
        return self.describe(e)

    def play_liked(self, i):
        items = self.lists["liked"].items
        # Send a window of Liked Songs so next/previous keep working.
        start = max(0, i - 20)
        uris = [t["uri"] for t in items[start:start + 100]]
        self.after_play(items[i])
        self.do(self.sp.play, (None, uris, {"position": i - start}), key="play")

    def play_playlist(self, shuffle=False, track=None):
        pl = self.playlist
        if not pl:
            return
        if shuffle:
            if self.state:
                self.state["shuffle"] = True
            self.do(self.sp.shuffle, (True,), key="shuffle")
        offset = {"uri": track["uri"]} if track else None
        self.after_play(track)
        self.do(self.sp.play, (pl["uri"], None, offset), key="play")

    def after_play(self, track):
        if track and self.state is not None:
            self.state["track"] = track
            self.state["progress"] = 0
            self.state["at"] = ticks_ms()
            self.state["playing"] = True
        self.dirty_mini = True
        if self.screen in ("liked", "playlist"):
            self.dirty0 = True

    def toggle_play(self):
        st = self.state
        self.dirty1 = self.dirty_mini = True
        if not st:
            self.do(self.sp.resume)
            return

        def flip():
            if st["playing"]:
                st["progress"] = self.progress()
            st["playing"] = not st["playing"]
            st["at"] = ticks_ms()

        flip()
        self.do(self.sp.resume if st["playing"] else self.sp.pause, undo=flip, key="playpause")

    def skip(self, forward):
        st = self.state
        if st:
            st["progress"] = 0
            st["at"] = ticks_ms()
            self.dirty1 = self.dirty_mini = True
        self.do(self.sp.next if forward else self.sp.previous)

    def seek(self, frac):
        st = self.state
        if not st or not st["track"]:
            return
        ms = int(max(0.0, min(1.0, frac)) * st["track"]["ms"])
        st["progress"] = ms
        st["at"] = ticks_ms()
        self.dirty1 = True
        self.do(self.sp.seek, (ms,), key="seek")

    def change_volume(self, delta):
        st = self.state
        if not st:
            return
        dev = st["device"]
        if dev["volume"] is None or not dev["can_volume"]:
            self.show_toast("This device doesn't allow volume control.")
            return
        dev["volume"] = max(0, min(100, dev["volume"] + delta))
        self.dirty1 = True
        self.do(self.sp.volume, (dev["volume"],), key="volume")

    def toggle_shuffle(self):
        st = self.state
        if not st:
            return

        def flip():
            st["shuffle"] = not st["shuffle"]

        flip()
        self.dirty1 = True
        self.do(self.sp.shuffle, (st["shuffle"],), undo=flip, key="shuffle")

    def cycle_repeat(self):
        st = self.state
        if not st:
            return
        before = st["repeat"]
        st["repeat"] = {"off": "context", "context": "track"}.get(before, "off")
        self.dirty1 = True

        def undo():
            st["repeat"] = before

        self.do(self.sp.repeat, (st["repeat"],), undo=undo, key="repeat")

    def toggle_leds(self):
        self.leds = not self.leds
        self.presto.auto_ambient_leds(self.leds)
        if not self.leds:
            for i in range(7):
                self.presto.set_led_rgb(i, 0, 0, 0)
        self.dirty1 = True

    def use_device(self, dv):
        items = self.lists["devices"].items
        before = [o["active"] for o in items]
        for other in items:
            other["active"] = other["id"] == dv["id"]
        self.dirty0 = True
        self.show_toast("Moving playback to " + ascii(dv["name"]))

        def undo():
            for o, was in zip(items, before):
                o["active"] = was

        self.do(self.sp.transfer, (dv["id"], True), undo=undo, key="transfer")

    def progress(self):
        st = self.state
        if not st or not st["track"]:
            return 0
        p = st["progress"]
        if st["playing"]:
            p += ticks_diff(ticks_ms(), st["at"])
        return min(p, st["track"]["ms"] or p)

    # ------------------------------------------------------------ navigation

    def pager(self):
        if self.screen == "now":
            return None
        return self.lists.get(self.screen)

    def go_tab(self, tab):
        self.tab = tab
        self.screen = tab
        if tab == "devices":
            self.lists["devices"].reset()
        self.leave_now()

    def open_playlist(self, pl):
        self.playlist = pl
        self.lists["playlist"] = Pager(lambda off: self.sp.playlist_items(pl["id"], off))
        self.screen = "playlist"
        self.leave_now()

    def open_now(self):
        self.screen = "now"
        self.controls = True
        self.controls_at = ticks_ms()
        self.art_drawn = None
        self.velocity = 0
        self.dirty0 = self.dirty1 = True
        self.soon(0)

    def leave_now(self):
        self.art_drawn = None
        self.velocity = 0
        self.pressed_row = None
        self.dirty0 = self.dirty1 = True

    def show_toast(self, msg):
        self.toast = msg
        self.toast_until = ticks_ms() + TOAST_MS
        self.dirty1 = True

    # ------------------------------------------------------------ touch

    def handle(self, ev, now):
        kind = ev[0]
        if self.screen == "now":
            self.handle_now(ev)
            return
        pager = self.pager()
        if kind == "press":
            self.velocity = 0
            self.pull = 0
            x, y = ev[1], ev[2]
            if pager and LIST_TOP <= y < LIST_BOTTOM:
                i = int((y - LIST_TOP + pager.scroll) // ROW)
                if i < len(pager.items):
                    self.pressed_row = i
                    self.dirty0 = True
        elif kind == "drag":
            if self.pressed_row is not None:
                self.pressed_row = None
            if ev[1] and pager and LIST_TOP <= self.gesture.y0 < LIST_BOTTOM:
                self.scroll_by(pager, -ev[1])
        elif kind == "release":
            self.pressed_row = None
            if pager:
                if self.pull > 70:
                    self.refresh(pager)
                else:
                    self.velocity = -ev[1]
            self.pull = 0
            self.dirty0 = True
        elif kind == "tap":
            self.pressed_row = None
            self.tap_library(ev[1], ev[2])
            self.dirty0 = True

    def scroll_by(self, pager, dy):
        if self.pull > 0 and dy > 0:     # pushing a pull-to-refresh back up
            take = min(self.pull, dy)
            self.pull -= take
            dy -= take
        s = pager.scroll + dy
        if s < 0:
            self.pull += -s
            s = 0
        pager.scroll = min(s, pager.max_scroll())
        self.dirty0 = True

    def coast(self, now):
        pager = self.pager()
        dt = max(1, min(50, ticks_diff(now, self.last_frame)))
        if not pager:
            self.velocity = 0
            return
        before = pager.scroll
        pager.scroll = max(0, min(pager.max_scroll(), pager.scroll + self.velocity * dt))
        self.velocity *= 0.95 ** (dt / 16)
        if abs(self.velocity) < 0.05 or pager.scroll == before:
            self.velocity = 0
        self.dirty0 = True

    def refresh(self, pager):
        pager.reset()
        self.soon(0)
        self.dirty0 = True

    def tap_library(self, x, y):
        if y < HEADER:
            if self.screen == "playlist":
                if x < 72:
                    self.go_tab(self.tab)
                elif 352 <= x < 412:
                    self.play_playlist(shuffle=True)
                elif x >= 412:
                    self.play_playlist()
            else:
                self.go_tab(TABS[min(2, x // 160)][0])
            return
        if y >= LIST_BOTTOM:
            if x >= 400 and self.state:
                self.toggle_play()
            else:
                self.open_now()
            return
        pager = self.pager()
        if not pager:
            return
        i = int((y - LIST_TOP + pager.scroll) // ROW)
        if i >= len(pager.items):
            return
        item = pager.items[i]
        if self.screen == "liked":
            self.play_liked(i)
        elif self.screen == "playlists":
            self.open_playlist(item)
        elif self.screen == "playlist":
            self.play_playlist(track=item)
        elif self.screen == "devices":
            self.use_device(item)

    def handle_now(self, ev):
        kind = ev[0]
        if kind == "drag":
            self.swipe += ev[1]
            return
        if kind == "release":
            dx, dy = ev[2], ev[3]
            self.swipe = 0
            if dy > 90 and abs(dy) > abs(dx):
                self.go_tab(self.tab)
            elif abs(dx) > 90 and abs(dx) > abs(dy):
                self.skip(dx < 0)
            return
        if kind != "tap":
            return
        x, y = ev[1], ev[2]
        self.controls_at = ticks_ms()
        if not self.controls:
            self.controls = True
            self.dirty1 = True
            return
        self.dirty1 = True
        if y < HEADER:
            if x < 80:
                self.go_tab(self.tab)
            elif 200 <= x < 280:
                self.change_volume(-10)
            elif 320 <= x < 400:
                self.change_volume(10)
            elif x >= 400:
                self.toggle_leds()
        elif y < PANEL_TOP:
            if self.state:
                self.controls = False
        elif SEEK_Y - 18 <= y <= SEEK_Y + 18 and 12 <= x <= W - 12:
            self.seek((x - 24) / (W - 48))
        elif y >= BUTTONS_Y - 36:
            col = min(4, x // 96)
            if col == 0:
                self.toggle_shuffle()
            elif col == 1:
                self.skip(False)
            elif col == 2:
                self.toggle_play()
            elif col == 3:
                self.skip(True)
            else:
                self.cycle_repeat()

    # ------------------------------------------------------------ drawing

    def render(self):
        d = self.d
        if self.dirty0:
            d.set_layer(0)
            if self.screen == "now":
                self.draw_art()
            else:
                self.draw_library()
            self.dirty_mini = False
        elif self.dirty_mini and self.screen != "now":
            d.set_layer(0)
            self.draw_mini()
        if self.dirty0 or self.dirty1 or self.screen != "now":
            d.set_layer(1)
            d.set_pen(self.CLEAR)
            d.clear()
            if self.screen == "now":
                self.draw_controls()
            self.draw_toast()
        self.dirty0 = self.dirty1 = self.dirty_mini = False
        self.presto.update()

    def text(self, s, x, y, scale, pen, thickness=2):
        d = self.d
        d.set_pen(pen)
        d.set_thickness(thickness)
        d.text(s, int(x), int(y), scale=scale)

    def text_c(self, s, cx, y, scale, pen, thickness=2):
        w = self.d.measure_text(s, scale)
        self.text(s, cx - w // 2, y, scale, pen, thickness)

    def wrap(self, s, cx, y, max_w, scale, pen, line_h):
        """Centred word-wrapped text (for short messages)."""
        words = s.split(" ")
        line = ""
        for w in words:
            trial = (line + " " + w).strip()
            if self.d.measure_text(trial, scale) > max_w and line:
                self.text_c(line, cx, y, scale, pen)
                y += line_h
                line = w
            else:
                line = trial
        if line:
            self.text_c(line, cx, y, scale, pen)

    def jpeg_box(self, data, x, y, box):
        """Decode a JPEG centred in a box, at the largest scale that covers it."""
        j = self.jpeg
        try:
            j.open_RAM(memoryview(data))
            w, h = j.get_width(), j.get_height()
            scale, f = self.jpegdec.JPEG_SCALE_FULL, 1
            for s, n in ((self.jpegdec.JPEG_SCALE_HALF, 2), (self.jpegdec.JPEG_SCALE_QUARTER, 4),
                         (self.jpegdec.JPEG_SCALE_EIGHTH, 8)):
                if min(w, h) // n >= box:
                    scale, f = s, n
            self.d.set_clip(x, y, box, box)
            j.decode(x + (box - w // f) // 2, y + (box - h // f) // 2, scale, dither=True)
            self.d.remove_clip()
            return True
        except Exception as e:   # bad or progressive JPEG: just leave a plain tile
            self.d.remove_clip()
            print("jpeg:", e)
            return False

    def thumb(self, images, x, y, box=THUMB):
        best = image_for(images, THUMB)
        data = best and self.thumbs.get(best[1])
        if not (data and self.jpeg_box(data, x, y, box)):
            d = self.d
            d.set_pen(self.PANEL)
            d.rectangle(x, y, box, box)
            # a little music note
            d.set_pen(self.DIM)
            cx, cy = x + box // 2, y + box // 2
            d.circle(cx - 6, cy + 8, box // 9)
            d.rectangle(cx - 6 + box // 9 - 3, cy - 12, 3, 20)
            d.rectangle(cx - 6 + box // 9 - 3, cy - 12, 12, 4)

    # ---- library ----

    def draw_library(self):
        d = self.d
        d.set_pen(self.BG)
        d.clear()
        pager = self.pager()
        if pager:
            self.draw_list(pager)
        self.draw_header()
        self.draw_mini()

    def draw_header(self):
        d = self.d
        d.set_pen(self.BG)
        d.rectangle(0, 0, W, HEADER)
        if self.screen == "playlist":
            pl = self.playlist
            d.set_pen(self.TEXT)
            icons.back(d, 30, 32, 26)
            name = fit(d, ascii(pl["name"]), 270, 0.75)
            self.text(name, 66, 32, 0.75, self.TEXT)
            d.set_pen(self.PANEL)
            d.circle(382, 32, 24)
            d.set_pen(self.TEXT)
            icons.shuffle(d, 382, 32, 22)
            d.set_pen(self.GREEN)
            d.circle(442, 32, 26)
            d.set_pen(self.INK)
            icons.play(d, 444, 32, 22)
        else:
            for i, (key, label) in enumerate(TABS):
                cx = i * 160 + 80
                active = key == self.screen
                self.text_c(label, cx, 30, 0.75, self.TEXT if active else self.DIM, 2)
                if active:
                    d.set_pen(self.GREEN)
                    d.rectangle(cx - 34, 54, 68, 4)
        d.set_pen(self.PANEL)
        d.rectangle(0, HEADER - 1, W, 1)

    def draw_list(self, pager):
        d = self.d
        playing = self.state and self.state["track"] and self.state["track"]["uri"]
        if self.pull > 20:
            self.text_c("Release to refresh" if self.pull > 70 else "Pull to refresh",
                        W // 2, LIST_TOP + 24, 0.55, self.DIM, 1)
        if not pager.items:
            if pager.error:
                self.wrap(pager.error, W // 2, LIST_TOP + 110, W - 80, 0.6, self.DIM, 30)
            elif pager.loaded:
                self.wrap(self.empty_message(), W // 2, LIST_TOP + 110, W - 80, 0.6, self.DIM, 30)
            else:
                self.text_c("Loading...", W // 2, LIST_TOP + LIST_H // 2, 0.7, self.DIM)
            return
        first = int(pager.scroll // ROW)
        last = min(len(pager.items), first + LIST_H // ROW + 2)
        for i in range(first, last):
            y = int(LIST_TOP + i * ROW - pager.scroll)
            item = pager.items[i]
            if i == self.pressed_row:
                d.set_pen(self.PRESSED)
                d.rectangle(0, max(y, LIST_TOP), W, ROW)
            if self.screen == "devices":
                self.draw_device_row(item, y)
            elif self.screen == "playlists":
                sub = "%s songs" % item["count"] if item["count"] is not None else ""
                if item["owner"]:
                    sub = (sub + " - " if sub else "") + "by " + ascii(item["owner"])
                self.draw_row(item["images"], ascii(item["name"]), sub, y, False)
            else:
                self.draw_row(item["images"], ascii(item["name"]), ascii(item["artist"]), y,
                              item["uri"] == playing)
        if pager.error and pager.loaded:
            y = int(LIST_TOP + last * ROW - pager.scroll)
            if y < LIST_BOTTOM:
                self.text_c("Couldn't load more. Pull down to retry.", W // 2, y + 30, 0.5, self.DIM, 1)
        elif pager.more and last == len(pager.items):
            y = int(LIST_TOP + last * ROW - pager.scroll)
            if y < LIST_BOTTOM:
                self.text_c("Loading...", W // 2, y + 30, 0.55, self.DIM, 1)

    def empty_message(self):
        if self.screen == "liked":
            return "No Liked Songs yet. Tap the heart on a song in Spotify to add it here."
        if self.screen == "playlists":
            return "You don't have any playlists yet."
        if self.screen == "devices":
            return "No devices are online. Open Spotify on your phone, computer or speaker, then pull down to refresh."
        return "This playlist is empty."

    def draw_row(self, images, title, sub, y, highlight):
        d = self.d
        self.thumb(images, 14, y + 8)
        max_w = W - 96 - 18
        self.text(fit(d, title, max_w, 0.7), 96, y + 30, 0.7, self.GREEN if highlight else self.TEXT, 2)
        if sub:
            self.text(fit(d, sub, max_w, 0.55), 96, y + 56, 0.55, self.DIM, 1)

    def draw_device_row(self, dv, y):
        d = self.d
        d.set_pen(self.GREEN if dv["active"] else self.PANEL)
        d.circle(46, y + 40, 30)
        d.set_pen(self.INK if dv["active"] else self.TEXT)
        icons.device(d, 46, y + 40, 28, dv["type"], self.GREEN if dv["active"] else self.PANEL)
        max_w = W - 96 - 18
        self.text(fit(d, ascii(dv["name"]), max_w, 0.7), 96, y + 30, 0.7,
                  self.GREEN if dv["active"] else self.TEXT, 2)
        sub = (dv["type"][:1].upper() + dv["type"][1:].lower()) if dv["type"] else "Device"
        if dv["active"]:
            sub = "Playing here - " + sub
        if dv["volume"] is not None:
            sub += " - volume %d%%" % dv["volume"]
        self.text(fit(d, sub, max_w, 0.55), 96, y + 56, 0.55, self.DIM, 1)

    def draw_mini(self):
        d = self.d
        y0 = LIST_BOTTOM
        d.set_pen(self.PANEL)
        d.rectangle(0, y0, W, MINI)
        st = self.state
        tr = st and st["track"]
        if not tr:
            msg = "Nothing playing. Tap a song to start." if not self.poll_error else "Can't reach Spotify right now."
            self.text_c(msg, W // 2, y0 + MINI // 2, 0.55, self.DIM, 1)
            return
        if tr["ms"]:
            d.set_pen(self.DIM)
            d.rectangle(0, y0, W, 3)
            d.set_pen(self.GREEN)
            d.rectangle(0, y0, int(W * self.progress() / tr["ms"]), 3)
        self.thumb(tr["images"], 10, y0 + 10, 52)
        max_w = 400 - 74 - 8
        self.text(fit(d, ascii(tr["name"]), max_w, 0.62), 74, y0 + 28, 0.62, self.TEXT, 2)
        dev = st["device"]["name"]
        sub = ascii(tr["artist"])
        if dev:
            sub = fit(d, sub, max_w - 120, 0.5) + "  on " + ascii(dev)
        self.text(fit(d, sub, max_w, 0.5), 74, y0 + 52, 0.5, self.DIM, 1)
        d.set_pen(self.TEXT)
        if st["playing"]:
            icons.pause(d, 440, y0 + MINI // 2, 26)
        else:
            icons.play(d, 440, y0 + MINI // 2, 26)

    # ---- now playing ----

    def draw_art(self):
        d = self.d
        st = self.state
        tr = st and st["track"]
        best = tr and image_for(tr["images"], 480)
        if best and self.art and self.art[0] == best[1]:
            if self.art_drawn == best[1]:
                return
            d.set_pen(self.BG)
            d.clear()
            self.jpeg_box(self.art[1], 0, 0, W)
            self.art_drawn = best[1]
            return
        d.set_pen(self.BG)
        d.clear()
        self.art_drawn = None
        if tr:
            self.thumb(tr["images"], W // 2 - 80, 50, 160)
            self.text_c("Loading cover...", W // 2, 236, 0.6, self.DIM, 1)
        else:
            self.text_c("Nothing playing", W // 2, 120, 0.9, self.TEXT)
            self.wrap("Pick a song in your library, or start Spotify on any device.",
                      W // 2, 170, W - 100, 0.6, self.DIM, 30)

    def draw_controls(self):
        d = self.d
        st = self.state
        tr = st and st["track"]
        if not self.controls:
            if tr and tr["ms"]:
                d.set_pen(self.GREEN)
                d.rectangle(0, H - 5, max(1, int(W * self.progress() / tr["ms"])), 5)
            return
        # top bar
        d.set_pen(self.OVERLAY)
        d.rectangle(0, 0, W, HEADER)
        d.set_pen(self.TEXT)
        icons.down(d, 36, 30, 28)
        if st and st["device"]["volume"] is not None:
            d.set_pen(self.TEXT)
            icons.minus(d, 240, 32, 22)
            icons.plus(d, 360, 32, 22)
            self.text_c("%d%%" % st["device"]["volume"], 300, 32, 0.6, self.TEXT, 2)
        d.set_pen(self.GREEN if self.leds else self.DIM)
        icons.bulb(d, 440, 34, 26, self.leds)

        # bottom panel
        d.set_pen(self.OVERLAY)
        d.rectangle(0, PANEL_TOP, W, H - PANEL_TOP)
        if not tr:
            return
        dev = st["device"]["name"]
        if dev:
            self.text(fit(d, "Playing on " + ascii(dev), W - 48, 0.5), 24, PANEL_TOP + 22, 0.5, self.GREEN, 1)
        self.text(fit(d, ascii(tr["name"]), W - 48, 0.9), 24, PANEL_TOP + 54, 0.9, self.TEXT, 2)
        self.text(fit(d, ascii(tr["artist"]), W - 48, 0.62), 24, PANEL_TOP + 86, 0.62, self.DIM, 1)

        # seek bar
        x0, x1 = 24, W - 24
        p = self.progress()
        frac = (p / tr["ms"]) if tr["ms"] else 0
        d.set_pen(self.PANEL)
        d.rectangle(x0, SEEK_Y - 2, x1 - x0, 5)
        d.set_pen(self.TEXT)
        d.rectangle(x0, SEEK_Y - 2, int((x1 - x0) * frac), 5)
        d.circle(x0 + int((x1 - x0) * frac), SEEK_Y, 8)
        self.text(clock(p), x0, SEEK_Y + 20, 0.45, self.DIM, 1)
        r = clock(tr["ms"])
        self.text(r, x1 - d.measure_text(r, 0.45), SEEK_Y + 20, 0.45, self.DIM, 1)

        # buttons: shuffle, previous, play/pause, next, repeat
        cy = BUTTONS_Y + 2
        d.set_pen(self.GREEN if st["shuffle"] else self.DIM)
        icons.shuffle(d, 48, cy, 26)
        if st["shuffle"]:
            d.circle(48, cy + 22, 3)
        d.set_pen(self.TEXT)
        icons.prev(d, 144, cy, 28)
        d.circle(240, cy, 32)
        d.set_pen(self.INK)
        if st["playing"]:
            icons.pause(d, 240, cy, 26)
        else:
            icons.play(d, 242, cy, 26)
        d.set_pen(self.TEXT)
        icons.next_(d, 336, cy, 28)
        on = st["repeat"] != "off"
        d.set_pen(self.GREEN if on else self.DIM)
        icons.repeat(d, 432, cy, 26, st["repeat"] == "track")
        if on:
            d.circle(432, cy + 22, 3)

    def draw_toast(self):
        if not self.toast:
            return
        d = self.d
        msg = self.toast
        scale = 0.55
        lines = []
        line = ""
        for w in msg.split(" "):
            trial = (line + " " + w).strip()
            if d.measure_text(trial, scale) > W - 80 and line:
                lines.append(line)
                line = w
            else:
                line = trial
        lines.append(line)
        h = 26 * len(lines) + 24
        y = (LIST_BOTTOM if self.screen != "now" else PANEL_TOP) - h - 12
        d.set_pen(self.TOAST)
        d.rectangle(24, y, W - 48, h)
        for i, ln in enumerate(lines):
            self.text_c(ln, W // 2, y + 24 + i * 26, scale, self.INK, 2)
