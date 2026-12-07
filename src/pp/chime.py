# A gentle alarm for the Presto's piezo buzzer.
#
# A piezo can only play one square-wave note at a time, so "gentle" comes from
# how it's played:
#   - soft notes: a shorter duty cycle makes the piezo quieter than the usual
#     50%, and each note fades away (duty steps down) like a struck chime
#     rather than switching off abruptly. (Too short and the piezo doesn't
#     move at all: a first version started at 0.6% and was silent.)
#   - a calm phrase: three notes rising through a major chord, then silence
#   - a slow start: the first phrases are soft and far apart; over the first
#     few minutes they get louder and come sooner, up to the buzzer's full
#     volume (a soft chime nobody hears is no alarm)
#
# update(now) is called from the clock's main loop and never blocks, so the
# screen stays responsive (tap to snooze) while it plays.

from pp.compat import ticks_diff

# F#8, G#8, A#8: the start of an F# major scale, centred on the buzzer's
# loudest pitch. A piezo is far louder near its resonance than away from it.
# On a real Presto, C6-G6 and C7-G7 were too quiet even at full duty, and
# tools/buzzer_sweep.py put the peak at 6.5 kHz (of 3-12 kHz), so the middle
# note sits right on it and the others within about 10%. Run the sweep to
# check yours.
PHRASE = (5920, 6645, 7459)
NOTE_MS = 480               # each note rings this long, fading
NOTE_GAP_MS = 90
PHRASE_MS = len(PHRASE) * (NOTE_MS + NOTE_GAP_MS)

QUIET_DUTY = 0.25           # the first phrases: softer, but clearly there
LOUD_DUTY = 0.5             # after RAMP_MS: the buzzer's full volume
RAMP_MS = 3 * 60 * 1000     # soft -> full over three minutes
PREVIEW = (QUIET_DUTY, (QUIET_DUTY + LOUD_DUTY) / 2, LOUD_DUTY)   # Test: start, middle, end
PREVIEW_GAP_MS = 700
FADE_TO = 0.4               # a note fades to this share of its peak, not silence
GAP_FIRST_MS = 14000        # silence between phrases, at first...
GAP_LAST_MS = 5000          # ...and once fully ramped up
GIVE_UP_MS = 15 * 60 * 1000 # stop on its own after this long


def level(elapsed_ms):
    """0 at the start, 1 once ramped up; eased so it lingers on quiet."""
    t = max(0.0, min(1.0, elapsed_ms / float(RAMP_MS)))
    return t * t


def note_duty(peak, into_note_ms):
    """A struck-chime envelope: a quick 30 ms rise, then a steady fade."""
    if into_note_ms < 30:
        return peak * into_note_ms / 30.0
    f = 1.0 - (into_note_ms - 30) / float(NOTE_MS - 30)
    return peak * (FADE_TO + (1.0 - FADE_TO) * f)


class Chime:
    def __init__(self, buzzer):
        self.buzzer = buzzer        # firmware presto.Buzzer: set_tone(freq, duty)
        self.start = None           # ticks_ms when the alarm began, or None
        self.phrase_at = 0          # when the current phrase began
        self.peak = 0.0
        self.tone = None            # last (freq, duty) sent, to skip repeats
        self.preview_i = None       # which PREVIEW phrase, while testing
        self.silence()

    @property
    def playing(self):
        return self.start is not None

    def begin(self, now):
        self.start = now
        self.phrase_at = now
        self.peak = QUIET_DUTY
        self.preview_i = None

    def preview(self, now):
        """One phrase each at the alarm's first, middle and final loudness."""
        self.begin(now)
        self.preview_i = 0
        self.peak = PREVIEW[0]

    def stop(self):
        self.start = None
        self.preview_i = None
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
        if self.preview_i is not None:
            into = ticks_diff(now, self.phrase_at)
            if into >= PHRASE_MS + PREVIEW_GAP_MS:
                self.preview_i += 1
                if self.preview_i >= len(PREVIEW):
                    self.stop()
                    return False
                self.phrase_at = now
                self.peak = PREVIEW[self.preview_i]
                into = 0
            self._play(into)
            return True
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
        self._play(into)
        return True

    def _play(self, into):
        """The sound `into` ms into the current phrase."""
        if into >= PHRASE_MS:
            self.silence()
            return
        i, into_note = divmod(into, NOTE_MS + NOTE_GAP_MS)
        if into_note >= NOTE_MS:
            self.silence()
        else:
            self._set(PHRASE[i], note_duty(self.peak, into_note))
