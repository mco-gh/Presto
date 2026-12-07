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

PITCHES = (500, 800, 1000, 1500, 2000, 2300, 2600, 2900, 3200, 3500, 4000, 4500, 5000, 6000)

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
