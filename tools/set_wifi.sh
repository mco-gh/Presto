#!/bin/bash
# Change the Wi-Fi network of the Presto plugged in over USB, and only that
# one: it edits the secrets.py on the Presto, not src/secrets.py on this
# computer, so other Prestos and later deploys keep your usual network.
# (To change it everywhere, run tools/setup_clock.py and redeploy instead.)
#
#   WIFI_SSID="Their network" WIFI_PASSWORD="..." tools/set_wifi.sh
#
# The Presto joins one network at a time, so this replaces the old one.
# Redeploying (tools/deploy.sh) puts your usual network back.
set -euo pipefail
: "${WIFI_SSID:?Set WIFI_SSID to the network name}"
: "${WIFI_PASSWORD?Set WIFI_PASSWORD (empty for an open network)}"
command -v mpremote >/dev/null || { echo "Install mpremote first: brew install mpremote" >&2; exit 1; }

# MicroPython to run on the Presto: drop any WIFI_ lines, add the new ones.
# python3 quotes the values, so any characters in them are safe.
code="$(python3 -c '
import sys
ssid, password = sys.argv[1], sys.argv[2]
new = "WIFI_SSID = %r\nWIFI_PASSWORD = %r\n" % (ssid, password)
print("""keep = [l for l in open("secrets.py") if not l.startswith(("WIFI_SSID", "WIFI_PASSWORD"))]
if keep and not keep[-1].endswith("\\n"):
    keep[-1] += "\\n"
with open("secrets.py", "w") as f:
    f.write("".join(keep) + %r)
print("Wi-Fi on the Presto is now", %r)""" % (new, ssid))
' "$WIFI_SSID" "$WIFI_PASSWORD")"

# While the clock runs, the Presto may not answer at first; pressing its
# RESET button helps. Each try gets 10 seconds.
echo "Connecting to the Presto (if this takes a while, press its RESET button)..."
for try in $(seq 1 30); do
  mpremote exec "$code" &
  pid=$!
  ( sleep 10; kill "$pid" 2>/dev/null ) &
  timer=$!
  if wait "$pid" 2>/dev/null; then
    kill "$timer" 2>/dev/null || true
    mpremote reset >/dev/null 2>&1 & rpid=$!
    ( sleep 10; kill "$rpid" 2>/dev/null ) &
    wait "$rpid" 2>/dev/null || true
    echo "Restarted the Presto: it will join $WIFI_SSID."
    exit 0
  fi
  kill "$timer" 2>/dev/null || true
  sleep 1
done
echo "Couldn't reach the Presto. Is it plugged in? Press RESET and run this again." >&2
exit 1
