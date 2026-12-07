# A gentle alarm for the Presto's piezo buzzer.
#
# A piezo can only play one square-wave note at a time, so "gentle" comes from
# how it's played:
#   - soft notes: a low duty cycle makes the piezo much quieter than the usual
#     50%, and each note fades away (duty steps down) like a struck chime
#     rather than switching off abruptly
#   - a calm phrase: three notes rising through a major chord, then silence
#   - a slow start: the first phrases are barely audible and far apart; over
#     the first few minutes they get a little louder and come a little sooner,
#     up to a cap that's still well under the piezo's full volume
#
# update(now) is called from the clock's main loop and never blocks, so the
# screen stays responsive (tap to snooze) while it plays.

from pp.compat import ticks_diff

# C6, E6, G6: in the piezo's middle range, where it sounds round rather than shrill
PHRASE = (1047, 1319, 1568)
NOTE_MS = 420               # each note rings this long, fading
NOTE_GAP_MS = 90
PHRASE_MS = len(PHRASE) * (NOTE_MS + NOTE_GAP_MS)

QUIET_DUTY = 0.006          # the first phrases: barely there
LOUD_DUTY = 0.12            # the cap after RAMP_MS (50% would be full volume)
RAMP_MS = 4 * 60 * 1000     # quiet -> cap over four minutes
GAP_FIRST_MS = 14000        # silence between phrases, at first...
GAP_LAST_MS = 5000          # ...and once fully ramped up
GIVE_UP_MS = 15 * 60 * 1000 # stop on its own after this long


def level(elapsed_ms):
    """0 at the start, 1 once ramped up; eased so it lingers on quiet."""
    t = max(0.0, min(1.0, elapsed_ms / float(RAMP_MS)))
    return t * t


def note_duty(peak, into_note_ms):
    """A struck-chime envelope: a quick 30 ms rise, then a smooth fade."""
    if into_note_ms < 30:
        return peak * into_note_ms / 30.0
    f = 1.0 - (into_note_ms - 30) / float(NOTE_MS - 30)
    return peak * f * f


class Chime:
    def __init__(self, buzzer):
        self.buzzer = buzzer        # firmware presto.Buzzer: set_tone(freq, duty)
        self.start = None           # ticks_ms when the alarm began, or None
        self.phrase_at = 0          # when the current phrase began
        self.peak = 0.0
        self.tone = None            # last (freq, duty) sent, to skip repeats
        self.silence()

    @property
    def playing(self):
        return self.start is not None

    def begin(self, now):
        self.start = now
        self.phrase_at = now
        self.peak = QUIET_DUTY

    def stop(self):
        self.start = None
        self.silence()

    def silence(self):
        self._set(0, 0)

    def _set(self, freq, duty):
        tone = (freq, round(duty, 4))
        if tone == self.tone:
            return
        self.tone = tone
        if self.buzzer:
            if freq and duty > 0:
                self.buzzer.set_tone(freq, duty)
            else:
                self.buzzer.set_tone(0)

    def gap_ms(self, elapsed_ms):
        return int(GAP_FIRST_MS + (GAP_LAST_MS - GAP_FIRST_MS) * level(elapsed_ms))

    def update(self, now):
        """Advance the sound. Returns False once it has given up."""
        if self.start is None:
            return False
        elapsed = ticks_diff(now, self.start)
        if elapsed >= GIVE_UP_MS:
            self.stop()
            return False
        into = ticks_diff(now, self.phrase_at)
        if into >= PHRASE_MS + self.gap_ms(elapsed):
            # next phrase, a little louder than the last
            self.phrase_at = now
            self.peak = QUIET_DUTY + (LOUD_DUTY - QUIET_DUTY) * level(elapsed)
            into = 0
        if into >= PHRASE_MS:
            self.silence()
            return True
        i, into_note = divmod(into, NOTE_MS + NOTE_GAP_MS)
        if into_note >= NOTE_MS:
            self.silence()
        else:
            self._set(PHRASE[i], note_duty(self.peak, into_note))
        return True
