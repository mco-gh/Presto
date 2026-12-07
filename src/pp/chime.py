# The alarm sound on the Presto's piezo buzzer: a steady, loud beep-beep-
# beep-beep that keeps going until you snooze or stop it.
#
# A piezo is loud only near its resonance. tools/buzzer_sweep.py found the
# Presto's at about 6.5 kHz, so every beep is at that pitch and full volume
# (a 50% duty cycle). An earlier, "gentle" version faded its notes, moved
# between pitches and left long gaps, and it was too quiet most of the time.
#
# update(now) is called from the clock's main loop and never blocks, so the
# screen stays responsive (tap to snooze) while it plays.

from pp.compat import ticks_diff

PITCH = 6500                # Hz: the buzzer's loudest (tools/buzzer_sweep.py)
DUTY = 0.5                  # full volume
BEEP_MS, BEEP_GAP_MS, BEEPS = 150, 50, 4
PAUSE_MS = 300              # after each group of four
CYCLE_MS = BEEPS * (BEEP_MS + BEEP_GAP_MS) + PAUSE_MS
PREVIEW_MS = 3 * CYCLE_MS   # the Test button plays three groups
GIVE_UP_MS = 15 * 60 * 1000 # stop on its own after this long


def sounding(into_cycle_ms):
    """Whether the buzzer is on at this point in a beep-beep-beep-beep cycle."""
    t = into_cycle_ms % CYCLE_MS
    if t >= BEEPS * (BEEP_MS + BEEP_GAP_MS):
        return False                 # the pause between groups
    return t % (BEEP_MS + BEEP_GAP_MS) < BEEP_MS


class Chime:
    def __init__(self, buzzer):
        self.buzzer = buzzer        # firmware presto.Buzzer: set_tone(freq, duty)
        self.start = None           # ticks_ms when it began, or None
        self.limit = GIVE_UP_MS
        self.on = None              # last state sent, to skip repeats
        self.silence()

    @property
    def playing(self):
        return self.start is not None

    def begin(self, now):
        self.start = now
        self.limit = GIVE_UP_MS

    def preview(self, now):
        """A few seconds of the alarm, for the Test button."""
        self.start = now
        self.limit = PREVIEW_MS

    def stop(self):
        self.start = None
        self.silence()

    def silence(self):
        self._set(False)

    def _set(self, on):
        if on == self.on:
            return
        self.on = on
        if self.buzzer:
            if on:
                self.buzzer.set_tone(PITCH, DUTY)
            else:
                self.buzzer.set_tone(0)

    def update(self, now):
        """Advance the sound. Returns False once it has finished (the Test
        preview's end, or the alarm giving up)."""
        if self.start is None:
            return False
        elapsed = ticks_diff(now, self.start)
        if elapsed >= self.limit:
            self.stop()
            return False
        self._set(sounding(elapsed))
        return True
