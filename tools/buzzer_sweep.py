# Find the pitch the Presto's buzzer is loudest at. A piezo's volume depends
# a lot on pitch, peaking near its resonance, so the alarm chime should sit
# close to that.
#
# Runs ON the Presto. With it plugged in over USB:
#
#     mpremote run tools/buzzer_sweep.py
#
# It plays each pitch at full volume for a moment and prints its number
# first, then lists them all again at the end. Note which number was loudest.
# (This stops whatever app was running; unplug and replug, or press reset,
# to start it again.)
import time

from presto import Buzzer

# The first sweep (500 Hz-6 kHz) found the top one, 6 kHz, loudest, so this
# one looks higher to find where it peaks.
PITCHES = (3000, 4000, 4500, 5000, 5500, 6000, 6500, 7000, 7500, 8000, 9000, 10000, 12000)

buzzer = Buzzer(43)
buzzer.set_tone(0)
print("Listen for the loudest. Starting in 2 seconds...")
time.sleep(2)
for i, hz in enumerate(PITCHES, 1):
    print("%2d: %d Hz" % (i, hz))
    buzzer.set_tone(hz, 0.5)
    time.sleep_ms(700)
    buzzer.set_tone(0)
    time.sleep_ms(500)
buzzer.set_tone(0)
print("Done. Pitches played:", ", ".join("%d: %d Hz" % (i, hz) for i, hz in enumerate(PITCHES, 1)))
