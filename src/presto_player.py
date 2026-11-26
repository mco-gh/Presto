# Presto Player: a Spotify library and remote for the Pimoroni Presto.
# Copy src/ to the Presto (tools/deploy.sh does it) and run this file.
# "tools/deploy.sh --autostart" also makes it start whenever the Presto boots.
import time

import jpegdec
from presto import Presto

presto = Presto(ambient_light=False, full_res=True, layers=2)
display = presto.display
W, H = display.get_bounds()
display.set_font("sans")


def splash(msg, sub=""):
    for layer in (1, 0):
        display.set_layer(layer)
        display.set_pen(display.create_pen(0, 0, 0) if layer else display.create_pen(18, 18, 18))
        display.clear()
    green = display.create_pen(30, 215, 96)
    display.set_pen(green)
    display.circle(W // 2, 150, 56)
    display.set_pen(display.create_pen(18, 18, 18))
    display.triangle(W // 2 - 18, 122, W // 2 - 18, 178, W // 2 + 30, 150)
    display.set_pen(display.create_pen(245, 245, 245))
    display.set_thickness(3)
    title = "Presto Player"
    display.text(title, (W - display.measure_text(title, 1.1)) // 2, 262, scale=1.1)
    display.set_thickness(2)
    display.set_pen(display.create_pen(167, 167, 167))
    for i, line in enumerate((msg, sub)):
        if line:
            display.text(line, (W - display.measure_text(line, 0.6)) // 2, 330 + i * 32, scale=0.6)
    presto.update()


try:
    import secrets
    cfg = (secrets.WIFI_SSID, secrets.SPOTIFY_CLIENT_ID, secrets.SPOTIFY_CLIENT_SECRET,
           secrets.SPOTIFY_REFRESH_TOKEN)
except (ImportError, AttributeError):
    splash("No Spotify sign-in found", "Run tools/setup_spotify.py first")
    raise SystemExit

splash("Connecting to Wi-Fi...", secrets.WIFI_SSID)
while True:
    try:
        presto.connect()
    except Exception as e:
        print("wifi:", e)
    if presto.wifi.isconnected():
        break
    splash("Couldn't join Wi-Fi", "Retrying " + secrets.WIFI_SSID)
    time.sleep(3)

from pp.spotify import Spotify, SpotifyError  # noqa: E402
from pp.app import App  # noqa: E402

splash("Signing in to Spotify...")
sp = Spotify(secrets.SPOTIFY_CLIENT_ID, secrets.SPOTIFY_CLIENT_SECRET, secrets.SPOTIFY_REFRESH_TOKEN,
             getattr(secrets, "SPOTIFY_DEVICE_ID", "") or None)
while True:
    try:
        sp.refresh()
        break
    except SpotifyError as e:
        print("spotify:", e.status, e.message)
        splash("Spotify sign-in failed", "Run tools/setup_spotify.py again")
        raise SystemExit
    except OSError as e:
        print("spotify:", e)
        splash("Can't reach Spotify", "Retrying...")
        time.sleep(3)

App(presto, sp, jpegdec, getattr(secrets, "SPOTIFY_DEVICE_ID", "") or None).run()
