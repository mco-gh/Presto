# Presto

Two apps for the [Pimoroni Presto](https://shop.pimoroni.com/products/presto):

- **[Spotify](#spotify)**: a library and remote for Spotify (`presto_app.py`).
- **[Clock](#clock)**: a clock with an alarm that sets itself from network time and handles daylight saving on its own (`clock_app.py`).

## Spotify

Browse your **Liked Songs** and **playlists** on the Presto's 4" touchscreen and tap one to play it. The music plays on whatever Spotify device you already use (phone, computer, speaker, TV); the Presto controls it through Spotify Connect. The now-playing screen shows full-screen album art, and the Presto's backlight LEDs pick up its colours.

| Liked Songs | Playlist | Devices | Now playing | Art only |
|---|---|---|---|---|
| ![](docs/liked.png) | ![](docs/playlist.png) | ![](docs/devices.png) | ![](docs/now-playing.png) | ![](docs/art.png) |

*(Screenshots here are from the desktop simulator, with a made-up library.)*

### What it does

- **Liked**: your Liked Songs, newest first. Tap a song to play it, and next/previous carry on through the list.
- **Playlists**: your playlists. Tap one to see its songs; tap a song to play the playlist from there, or use ▶ / shuffle in the header.
- **Devices**: every Spotify device that's online. Tap one to move playback there.
- **Mini player** along the bottom: what's playing and where; tap ▶/❚❚ to play or pause, or anywhere else to open the now-playing screen.
- **Now playing**: full-screen cover art. Tap it for the controls: play/pause, previous/next, a seek bar (tap anywhere on it), shuffle, repeat (off → all → one), volume −/+, and an LED on/off switch. The controls hide after a few seconds; tap the art to bring them back. Swipe left/right to skip, and swipe down (or tap the chevron) to go back to the library.
- Drag lists to scroll, and pull down at the top to refresh.

If nothing is playing anywhere, the app wakes your default device (picked during setup), or failing that the first one online.

## Clock

| Analog | Digital | Settings | Brightness | Alarm |
|---|---|---|---|---|
| ![](docs/clock-analog.png) | ![](docs/clock-digital.png) | ![](docs/clock-settings.png) | ![](docs/clock-brightness.png) | ![](docs/clock-alarm.png) |

- **Always right.** The clock sets itself from network time (NTP) when it starts and every 6 hours after, so it never drifts. It knows your time zone's daylight-saving rule, so it moves between summer and winter time by itself, offline, with nothing to adjust.
- **Follows you.** Once a day the clock works out which time zone it's in, and if you've moved it somewhere else it switches over by itself. NTP only gives UTC, so it asks a free IP-location service (geojs.io, falling back to ipwho.is and ipapi.co) which zone its Wi-Fi's public address is in, then looks up that zone's daylight-saving rule in `zones.txt`, a table of every zone's rule copied from your computer. Those services see the Presto's public IP address and nothing else. IP location is usually right to the region, but a VPN, some mobile hotspots, or being close to a zone border can fool it; to keep a fixed zone instead, set `PRESTO_CLOCK_TZ_AUTO=0` in [step 2b](#2b-clock-settings-on-your-computer). With a microSD card it remembers the zone it found, so it's right straight after a restart.
- **Two faces.** Analog, with tapered hands and a coral seconds hand; or Digital, with big slanted seven-segment numerals, the date, and a bar that fills over each minute. Swipe left or right to switch.
- **Brightness by touch.** Drag up or down anywhere on the screen to brighten or dim it; a gauge shows the level while you drag.
- **Settings.** Tap the screen for a sheet with the alarm, a brightness slider, Analog/Digital and 12h/24h. Tap the clock face (or wait a few seconds) to close it.
- **An alarm.** In the settings sheet, flip the bell switch and set the time with **Hr −/+** and **Min −/+** (hold a button to step quickly; changing the time switches the alarm on). **Test** plays a few seconds of it so you can hear it straight away. When the alarm is on, its time shows in the top-left corner. At alarm time the Presto's buzzer beeps loudly and steadily (beep-beep-beep-beep, a short pause, and again) while the screen brightens. Tap anywhere to snooze for 9 minutes (the corner shows "Zz" and when it'll sound again), or tap **Stop**. If nobody answers, it stops by itself after 15 minutes.

**Saving settings:** with a microSD card in the Presto, changes you make on the screen (alarm, brightness, face, 12/24h) are saved to `clock_settings.json` on the card a moment after you make them, and come back when it restarts. Any small card formatted FAT32 will do. Without a card they last until the Presto restarts, and it powers on with the settings from setup (see [step 2b](#2b-clock-settings-on-your-computer)). It doesn't save to the Presto's own memory because of a firmware bug: see [Firmware v2.0.0 and saving](#firmware-v200-and-saving).

## What you need

- A Pimoroni Presto with its standard MicroPython firmware.
- For the Spotify app, **Spotify Premium.** Spotify only lets Premium accounts control playback through its API, and since February 2026 Development Mode apps (which is what you'll make below) need a Premium owner too.
- Optionally, a microSD card in the Presto, so the clock remembers changes you make on screen.
- Python 3 on your computer, plus `mpremote` (`brew install mpremote`, or `pipx install mpremote`) or Thonny to copy files to the Presto.

## Setup

The clock only needs [step 2b](#2b-clock-settings-on-your-computer) and [step 3](#3-copy-it-to-the-presto).

### 1. Make a Spotify app

1. Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and **Create app**.
2. Any name and description will do. Under **Redirect URIs** add `http://127.0.0.1:8888/callback`, and tick **Web API**.
3. Open the app's **Settings** and note its **Client ID** and **Client secret**.

### 2. Sign in to Spotify (on your computer)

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

This also saves your time zone for the clock, so you can skip step 2b.

### 2b. Clock settings (on your computer)

Both apps share one Wi-Fi setting, `WIFI_SSID` / `WIFI_PASSWORD` in `src/secrets.py`. If you've already run `tools/setup_spotify.py`, the clock uses the same network and you don't need to give it again:

```bash
python3 tools/setup_clock.py
```

Setting up the clock on its own, give it the Wi-Fi details the first time:

```bash
export WIFI_SSID="Your network"
export WIFI_PASSWORD="..."
python3 tools/setup_clock.py
```

To change networks later, run either setup script with the new `WIFI_SSID`/`WIFI_PASSWORD` and redeploy; both apps pick it up.

To move just one Presto to another network (say, one you're giving to a friend), plug it in and run:

```bash
WIFI_SSID="Their network" WIFI_PASSWORD="..." tools/set_wifi.sh
```

That changes only the `secrets.py` on that Presto, not the one on your computer, and restarts it. A Presto joins one network at a time, so this replaces the old one; redeploying puts yours back. If it can't reach the Presto, press the Presto's RESET button while it's trying.

It starts with your computer's time zone (the clock then keeps track of where it is; see [Follows you](#clock)) and 12/24-hour setting. To pick others, set `PRESTO_TIMEZONE` (e.g. `America/New_York`) or `PRESTO_CLOCK_24H=1` first. `PRESTO_CLOCK_FACE=digital` and `PRESTO_CLOCK_BRIGHTNESS=40` (percent) set how it looks when it powers on, and `PRESTO_CLOCK_ALARM=6:45` (24-hour; `off` to clear it) sets an alarm that survives restarts. With a microSD card, settings saved on the card win over these; to go back to the setup values, delete `clock_settings.json` from the card. `PRESTO_CLOCK_TZ_AUTO=0` keeps the time zone fixed instead of following the Presto's location. It adds to `src/secrets.py` without touching any Spotify settings already there, and refreshes `src/zones.txt`, the time-zone rules.

### 3. Copy it to the Presto

Plug the Presto in over USB-C and run:

```bash
tools/deploy.sh --autostart clock
```

This copies `src/pp/`, both apps, `src/secrets.py` and `src/zones.txt` to the Presto, and makes the clock start every time the Presto powers on. Use `--autostart` (or `--autostart spotify`) to start the Spotify app instead, or leave `--autostart` off to start nothing automatically. `--autostart` replaces the Presto's `main.py`, and the first time it saves the old one as `main_launcher.py`.

**With Thonny instead:** upload the `pp` folder, `presto_app.py`, `clock_app.py`, `secrets.py` and `zones.txt` from `src/` to the Presto's root, then open the app you want and click Run.

## Good to know

- **Playlists you don't own:** since February 2026 Spotify's API only lists the songs in playlists you own or collaborate on. Other playlists (ones you follow, or Spotify's own, like Discover Weekly) still appear and still play; the Presto just can't show their track list.
- **Refreshing:** the Presto checks what's playing every 4 seconds on the now-playing screen and every 8 seconds elsewhere, and right after you press anything.
- **Responsiveness:** a tap changes the screen straight away and the command goes to Spotify just after; if Spotify refuses it, the screen switches back and says why. Background work (album art, thumbnails, checking what's playing) only happens once you've stopped touching the screen. If anything still feels slow, run the app from Thonny: Spotify calls slower than 0.4 s are printed in its console.
- **Text:** the Presto's built-in font is ASCII-only, so accented letters are shown plain (Beyoncé → Beyonce) and other scripts are left out.
- **Sign-in trouble:** if the Presto says Spotify sign-in failed, run `tools/setup_spotify.py` again and redeploy.
- **Clock says "Setting the time...":** it hasn't reached network time yet (Wi-Fi or NTP); it keeps retrying every 30 seconds. Once set, the Presto's clock keeps running even if Wi-Fi drops.
- <a id="firmware-v200-and-saving"></a>**Firmware v2.0.0 and saving:** Pimoroni's Presto firmware v2.0.0 freezes whenever a program writes a file while the screen is running ([pimoroni/presto#121](https://github.com/pimoroni/presto/issues/121); a fix, [#122](https://github.com/pimoroni/presto/pull/122), isn't released yet). So neither app writes to the Presto's own memory: the clock saves its settings to a microSD card instead (a separate chip, so the bug doesn't apply) or, without one, keeps them until it restarts; and the Spotify app keeps any renewed sign-in token in memory. Once a fixed firmware is out, set `CAN_WRITE_FLASH = True` in `src/pp/compat.py` and redeploy to save them again.
- **If an app hits an error,** it prints the details to the console (visible when run from Thonny) and keeps going, rather than freezing.
- **Alarm volume:** the beep is always the buzzer's full volume, but a piezo is much louder at some pitches than others. It's set to 6.5 kHz, the loudest on the Presto tested. If yours sounds quiet, run `mpremote run tools/buzzer_sweep.py`, which plays a numbered series of pitches, then set `PITCH` at the top of `src/pp/chime.py` to the loudest and redeploy.
- **Daylight-saving rules:** if a government ever changes them, update your computer, then run `tools/setup_clock.py` again (it rewrites `src/zones.txt`) and redeploy.

## Development

Both apps are plain MicroPython in `src/pp/`:

| File | What's in it |
|---|---|
| `app.py` | Spotify: screens, touch handling, drawing |
| `clock.py` | Clock: faces, brightness and settings, alarm, NTP resync |
| `chime.py` | the alarm's beeping on the piezo buzzer |
| `sd.py` | mounting the microSD card, and saving small files on it safely |
| `tzdetect.py` | which time zone the Presto is in, from IP location and `zones.txt` |
| `tz.py` | local time from UTC with a POSIX TZ rule (daylight saving included) |
| `spotify.py` | a small Spotify Web API client (token refresh, library, player) |
| `http.py` | HTTPS with kept-alive connections (one TLS handshake per server, not per request) |
| `gesture.py` | taps, drags and flings from raw touch samples |
| `icons.py` | player icons drawn from shapes, so there are no image files |
| `text.py` | ASCII folding, "..." truncation, m:ss |

You can work on it without a Presto:

```bash
python3 -m unittest discover tests     # client, HTTP, gesture, time-zone, clock, alarm, settings and zone-detection tests
python3 -m pip install pillow
python3 sim/run.py                     # Spotify app against a fake account, saves sim/out/*.png
python3 sim/clock_run.py               # the clock at a fixed time, saves sim/out/clock-*.png
```

The simulator draws with Pillow and approximates the Presto's Hershey "sans" font with Helvetica, so text widths are close but not exact. It also has a stand-in for the firmware's PicoVector library, which the clock uses to draw its hands and numerals with smooth (antialiased) edges.
