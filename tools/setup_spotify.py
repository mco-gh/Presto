#!/usr/bin/env python3
"""Presto setup: sign in to Spotify once and write src/secrets.py.

Run this on your computer (not the Presto). It reads everything private from
environment variables, so nothing secret ever has to be typed into a file
that's tracked by git:

    SPOTIFY_CLIENT_ID      from your app at developer.spotify.com/dashboard
    SPOTIFY_CLIENT_SECRET  same place
    WIFI_SSID              the network the Presto should join
    WIFI_PASSWORD          its password

Optional:
    SPOTIFY_REDIRECT_URI   default http://127.0.0.1:8888/callback (must match
                           a Redirect URI on your Spotify app)

It opens your browser to Spotify's sign-in page, catches the redirect on
127.0.0.1, swaps the code for a refresh token, lets you pick a default
playback device, and writes src/secrets.py (which .gitignore keeps out of git),
keeping anything tools/setup_clock.py already put there. Copy that file to the
Presto along with the rest of src/ (tools/deploy.sh).

Only the Python standard library is used.
"""

import base64
import http.server
import json
import os
import secrets as pysecrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

import presto_config

SCOPES = " ".join([
    "user-read-playback-state",
    "user-modify-playback-state",
    "user-read-currently-playing",
    "user-library-read",
    "playlist-read-private",
    "playlist-read-collaborative",
])



def need(name):
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit("Missing environment variable %s (see the README)." % name)
    return value


def post_form(url, fields, client_id, client_secret):
    data = urllib.parse.urlencode(fields).encode()
    auth = base64.b64encode(("%s:%s" % (client_id, client_secret)).encode()).decode()
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": "Basic " + auth,
        "Content-Type": "application/x-www-form-urlencoded",
    })
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit("Spotify refused the token request (%d): %s" % (e.code, e.read().decode()))


def get_json(url, token):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req) as r:
        body = r.read()
        return json.loads(body) if body else {}


def wait_for_code(redirect_uri, state):
    parsed = urllib.parse.urlparse(redirect_uri)
    if parsed.hostname not in ("127.0.0.1", "localhost", "[::1]"):
        sys.exit("SPOTIFY_REDIRECT_URI must point at 127.0.0.1 so this script can catch it.")
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlparse(self.path)
            if url.path != parsed.path:
                self.send_response(404)
                self.end_headers()
                return
            q = urllib.parse.parse_qs(url.query)
            result.update({k: v[0] for k, v in q.items()})
            ok = "code" in result and result.get("state") == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = ("Presto is signed in. You can close this tab and go back to the terminal."
                   if ok else "Sign-in didn't work: %s" % result.get("error", "state mismatch"))
            self.wfile.write(("<!doctype html><title>Presto</title>"
                              "<body style='font:20px system-ui;padding:3em'>%s</body>" % msg).encode())
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer((parsed.hostname.strip("[]"), parsed.port or 80), Handler)
    server.serve_forever()
    if result.get("state") != state or "code" not in result:
        sys.exit("Spotify sign-in failed: %s" % result.get("error", "state mismatch"))
    return result["code"]


def pick_device(token):
    try:
        devices = get_json("https://api.spotify.com/v1/me/player/devices", token).get("devices", [])
    except urllib.error.HTTPError as e:
        print("Couldn't list devices (%d); skipping default device." % e.code)
        return "", ""
    if not devices:
        print("No Spotify devices are online right now. That's fine: the app will")
        print("use whichever device is active, and you can pick one on its Devices tab.")
        return "", ""
    print("\nSpotify devices online now:")
    for i, d in enumerate(devices, 1):
        print("  %d. %s (%s)%s" % (i, d["name"], d["type"], "  <- active" if d.get("is_active") else ""))
    choice = input("Default device when nothing is playing [1-%d, Enter for none]: " % len(devices)).strip()
    if choice.isdigit() and 1 <= int(choice) <= len(devices):
        d = devices[int(choice) - 1]
        return d["id"], d["name"]
    return "", ""


def main():
    client_id = need("SPOTIFY_CLIENT_ID")
    client_secret = need("SPOTIFY_CLIENT_SECRET")
    ssid = need("WIFI_SSID")
    wifi_password = need("WIFI_PASSWORD")
    redirect_uri = os.environ.get("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8888/callback")

    state = pysecrets.token_urlsafe(16)
    url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "state": state,
    })
    print("Opening Spotify sign-in in your browser. If it doesn't open, visit:\n  " + url)
    webbrowser.open(url)
    code = wait_for_code(redirect_uri, state)

    tokens = post_form("https://accounts.spotify.com/api/token", {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
    }, client_id, client_secret)
    me = get_json("https://api.spotify.com/v1/me", tokens["access_token"])
    print("Signed in as %s." % (me.get("display_name") or me.get("id")))

    device_id, device_name = pick_device(tokens["access_token"])

    rule, zone_name = presto_config.detect_timezone()
    existing = presto_config.read_secrets()
    updates = {
        "WIFI_SSID": ssid,
        "WIFI_PASSWORD": wifi_password,
        "SPOTIFY_CLIENT_ID": client_id,
        "SPOTIFY_CLIENT_SECRET": client_secret,
        "SPOTIFY_REFRESH_TOKEN": tokens["refresh_token"],
        "SPOTIFY_DEVICE_ID": device_id,
        "TIMEZONE": rule,                 # for the clock app
        "TIMEZONE_NAME": zone_name,
    }
    if "CLOCK_24H" not in existing:
        updates["CLOCK_24H"] = presto_config.prefers_24h()
    out = presto_config.write_secrets(updates)
    print("\nWrote %s (Spotify sign-in, Wi-Fi, time zone %s)." % (os.path.relpath(out), zone_name))
    print("Copy it to the Presto with tools/deploy.sh (see README).")

if __name__ == "__main__":
    main()
