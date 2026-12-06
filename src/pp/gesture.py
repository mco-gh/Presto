# Turns raw touch samples (pressed?, x, y) into taps, long presses and
# vertical drags with a little momentum. Pure Python, so it's unit-tested
# on the desktop.

SLOP = 14          # px a finger may wander and still count as a tap
LONG_MS = 600      # hold this long without moving for a long press


class Gesture:
    def __init__(self):
        self.down = False
        self.dragging = False
        self.long_fired = False
        self.x0 = self.y0 = 0
        self.x = self.y = 0
        self.t0 = 0
        self.last_x = 0
        self.last_y = 0
        self.last_t = 0
        self.velocity = 0.0   # px per ms, positive = finger moving down

    def update(self, pressed, x, y, now):
        """Returns a list of events:
        ("press", x, y), ("tap", x, y), ("long", x, y),
        ("drag", dy) whenever the finger moves, with dy = vertical pixels
        moved since the last sample (the current x/y are on the Gesture),
        ("release", velocity, dx, dy) at the end of a drag, with the
        drag's total dx/dy."""
        ev = []
        if pressed and not self.down:
            self.down = True
            self.dragging = False
            self.long_fired = False
            self.x0 = self.x = x
            self.y0 = self.y = y
            self.last_y = y
            self.t0 = self.last_t = now
            self.velocity = 0.0
            ev.append(("press", x, y))
        elif pressed and self.down:
            self.x, self.y = x, y
            if not self.dragging and (abs(y - self.y0) > SLOP or abs(x - self.x0) > SLOP):
                self.dragging = True
                self.last_x = self.x0
                self.last_y = self.y0
            if self.dragging:
                dy = y - self.last_y
                dt = now - self.last_t
                if dt > 0:
                    # smoothed so one jittery sample doesn't fling the list
                    self.velocity = 0.6 * (dy / dt) + 0.4 * self.velocity
                # sideways moves count too (sliders), not just up/down
                if dy or x != self.last_x:
                    ev.append(("drag", dy))
                self.last_x = x
                self.last_y = y
                self.last_t = now
            elif not self.long_fired and now - self.t0 >= LONG_MS:
                self.long_fired = True
                ev.append(("long", self.x0, self.y0))
        elif not pressed and self.down:
            self.down = False
            if self.dragging:
                # a finger that stopped before lifting shouldn't fling
                v = self.velocity if now - self.last_t < 80 else 0.0
                ev.append(("release", v, self.x - self.x0, self.y - self.y0))
            elif not self.long_fired:
                ev.append(("tap", self.x0, self.y0))
            self.dragging = False
        return ev
