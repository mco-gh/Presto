# Presto

A Spotify library and remote for the [Pimoroni Presto](https://shop.pimoroni.com/products/presto).

Browse your **Liked Songs** and **playlists** on the Presto's 4" touchscreen and tap one to play it. The music plays on whatever Spotify device you already use (phone, computer, speaker, TV); the Presto controls it through Spotify Connect. The now-playing screen shows full-screen album art, and the Presto's backlight LEDs pick up its colours.

| Liked Songs | Playlist | Devices | Now playing | Art only |
|---|---|---|---|---|
| ![](docs/liked.png) | ![](docs/playlist.png) | ![](docs/devices.png) | ![](docs/now-playing.png) | ![](docs/art.png) |

*(Screenshots are from the desktop simulator, with a made-up library.)*

## What it does

- **Liked**: your Liked Songs, newest first. Tap a song to play it, and next/previous carry on through the list.
- **Playlists**: your playlists. Tap one to see its songs; tap a song to play the playlist from there, or use ▶ / shuffle in the header.
- **Devices**: every Spotify device that's online. Tap one to move playback there.
- **Mini player** along the bottom: what's playing and where; tap ▶/❚❚ to play or pause, or anywhere else to open the now-playing screen.
- **Now playing**: full-screen cover art. Tap it for the controls: play/pause, previous/next, a seek bar (tap anywhere on it), shuffle, repeat (off → all → one), volume −/+, and an LED on/off switch. The controls hide after a few seconds; tap the art to bring them back. Swipe left/right to skip, and swipe down (or tap the chevron) to go back to the library.
- Drag lists to scroll, and pull down at the top to refresh.

If nothing is playing anywhere, the app wakes your default device (picked during setup), or failing that the first one online.

## What you need

- A Pimoroni Presto with its standard MicroPython firmware.
- **Spotify Premium.** Spotify only lets Premium accounts control playback through its API, and since February 2026 Development Mode apps (which is what you'll make below) need a Premium owner too.
- Python 3 on your computer, plus `mpremote` (`brew install mpremote`, or `pipx install mpremote`) or Thonny to copy files to the Presto.

## Setup

### 1. Make a Spotify app

1. Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and **Create app**.
2. Any name and description will do. Under **Redirect URIs** add `http://127.0.0.1:8888/callback`, and tick **Web API**.
3. Open the app's **Settings** and note its **Client ID** and **Client secret**.

### 2. Sign in (on your computer)

Your Spotify and Wi-Fi details come from environment variables, so they never go into a tracked file:

```bash
export SPOTIFY_CLIENT_ID=...        # from the dashboard
export SPOTIFY_CLIENT_SECRET=...
export WIFI_SSID="Your network"
export WIFI_PASSWORD="..."
python3 tools/setup_spotify.py
```

It opens Spotify's sign-in page in your browser. Once you approve, it asks which device to use when nothing is playing, then writes everything the Presto needs to `src/secrets.py`. That file holds your client secret and sign-in token, so `.gitignore` keeps it out of git. Treat it like a password.

(If you used a different Redirect URI in step 1, also set `SPOTIFY_REDIRECT_URI` to it. It has to be on `127.0.0.1`.)

### 3. Copy it to the Presto

Plug the Presto in over USB-C and run:

```bash
tools/deploy.sh
```

This copies `src/pp/`, `src/presto_app.py` and `src/secrets.py` to the Presto. To make the app start every time the Presto powers on, use `tools/deploy.sh --autostart`; it replaces the Presto's `main.py` and saves the old one as `main_launcher.py`.

**With Thonny instead:** upload the `pp` folder, `presto_app.py` and `secrets.py` from `src/` to the Presto's root, then open `presto_app.py` and click Run.

## Good to know

- **Playlists you don't own:** since February 2026 Spotify's API only lists the songs in playlists you own or collaborate on. Other playlists (ones you follow, or Spotify's own, like Discover Weekly) still appear and still play; the Presto just can't show their track list.
- **Refreshing:** the Presto checks what's playing every 4 seconds on the now-playing screen and every 8 seconds elsewhere, and right after you press anything.
- **Responsiveness:** a tap changes the screen straight away and the command goes to Spotify just after; if Spotify refuses it, the screen switches back and says why. Background work (album art, thumbnails, checking what's playing) only happens once you've stopped touching the screen. If anything still feels slow, run the app from Thonny: Spotify calls slower than 0.4 s are printed in its console.
- **Text:** the Presto's built-in font is ASCII-only, so accented letters are shown plain (Beyoncé → Beyonce) and other scripts are left out.
- **Sign-in trouble:** if the Presto says Spotify sign-in failed, run `tools/setup_spotify.py` again and redeploy.

## Development

The app is plain MicroPython in `src/pp/`:

| File | What's in it |
|---|---|
| `app.py` | screens, touch handling, drawing |
| `spotify.py` | a small Spotify Web API client (token refresh, library, player) |
| `http.py` | HTTPS with kept-alive connections (one TLS handshake per server, not per request) |
| `gesture.py` | taps, drags and flings from raw touch samples |
| `icons.py` | player icons drawn from shapes, so there are no image files |
| `text.py` | ASCII folding, "..." truncation, m:ss |

You can work on it without a Presto:

```bash
python3 -m unittest discover tests     # client, text and gesture tests
python3 -m pip install pillow
python3 sim/run.py                     # runs the real app against a fake account, saves sim/out/*.png
```

The simulator draws with Pillow and approximates the Presto's Hershey "sans" font with Helvetica, so text widths are close but not exact.
