#!/bin/bash
# Copy the Presto apps to a Pimoroni Presto plugged in over USB, using mpremote
# (brew install mpremote). Run tools/setup_spotify.py and/or
# tools/setup_clock.py first.
#
#   tools/deploy.sh                      copy both apps; run one from Thonny
#   tools/deploy.sh --autostart          ...and start the Spotify app at boot
#   tools/deploy.sh --autostart clock    ...and start the clock at boot
#
# --autostart writes a main.py, replacing the Presto's own main.py/launcher;
# the first time, the old one is saved as main_launcher.py.
set -euo pipefail
cd "$(dirname "$0")/../src"
if [ ! -f secrets.py ]; then
  echo "src/secrets.py is missing: run tools/setup_spotify.py or tools/setup_clock.py first." >&2
  exit 1
fi
command -v mpremote >/dev/null || { echo "Install mpremote first: brew install mpremote" >&2; exit 1; }

start=""
if [ "${1:-}" = "--autostart" ]; then
  case "${2:-spotify}" in
    spotify|presto) start="presto_app" ;;
    clock) start="clock_app" ;;
    *) echo "Unknown app '${2}': use spotify or clock." >&2; exit 1 ;;
  esac
fi

mpremote mkdir :pp 2>/dev/null || true
mpremote cp pp/*.py :pp/
mpremote cp presto_app.py clock_app.py secrets.py zones.txt :

if [ -n "$start" ]; then
  tmp="$(mktemp -d)"
  if mpremote cp :main.py "$tmp/old_main.py" 2>/dev/null \
      && ! grep -q -e "import presto_app" -e "import clock_app" "$tmp/old_main.py"; then
    mpremote cp "$tmp/old_main.py" :main_launcher.py
    echo "Saved the Presto's old main.py as main_launcher.py."
  fi
  printf 'import %s\n' "$start" > "$tmp/main.py"
  mpremote cp "$tmp/main.py" :main.py
  rm -rf "$tmp"
  echo "$start.py will start whenever the Presto boots."
fi
mpremote reset
echo "Done."
