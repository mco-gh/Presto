#!/bin/bash
# Copy the Presto app to a Pimoroni Presto plugged in over USB, using mpremote
# (brew install mpremote). Run tools/setup_spotify.py first.
#
#   tools/deploy.sh              copy the app; run presto_app.py from Thonny
#   tools/deploy.sh --autostart  also write a main.py that starts it at boot
#                                (this replaces the Presto's own main.py/launcher;
#                                 the old one is saved as main_launcher.py)
set -euo pipefail
cd "$(dirname "$0")/../src"
if [ ! -f secrets.py ]; then
  echo "src/secrets.py is missing: run tools/setup_spotify.py first." >&2
  exit 1
fi
command -v mpremote >/dev/null || { echo "Install mpremote first: brew install mpremote" >&2; exit 1; }

mpremote mkdir :pp 2>/dev/null || true
mpremote cp pp/*.py :pp/
mpremote cp presto_app.py secrets.py :

if [ "${1:-}" = "--autostart" ]; then
  tmp="$(mktemp -d)"
  if mpremote cp :main.py "$tmp/old_main.py" 2>/dev/null && ! grep -q "import presto_app" "$tmp/old_main.py"; then
    mpremote cp "$tmp/old_main.py" :main_launcher.py
    echo "Saved the Presto's old main.py as main_launcher.py."
  fi
  printf 'import presto_app\n' > "$tmp/main.py"
  mpremote cp "$tmp/main.py" :main.py
  rm -rf "$tmp"
  echo "The app will start whenever the Presto boots."
fi
mpremote reset
echo "Done."
