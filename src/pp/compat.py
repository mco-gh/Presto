# Small shims so the same code runs on the Presto (MicroPython) and in the
# desktop simulator / tests (CPython).
import time

try:
    ticks_ms = time.ticks_ms
    ticks_diff = time.ticks_diff
    sleep_ms = time.sleep_ms
except AttributeError:  # CPython
    def ticks_ms():
        return int(time.monotonic() * 1000)

    def ticks_diff(a, b):
        return a - b

    def sleep_ms(ms):
        time.sleep(ms / 1000)

try:
    import ujson as json
except ImportError:
    import json

try:
    import gc

    def collect():
        gc.collect()
except ImportError:
    def collect():
        pass


# Writing files on the Presto can freeze it: firmware v2.0.0 hangs on any
# flash write while the display is running (pimoroni/presto#121, fix in
# pimoroni/presto#122, not yet released). So the apps don't write files while
# they run. Set this to True once you're on firmware with that fix.
CAN_WRITE_FLASH = False


def report(e):
    """Print an exception with its traceback (MicroPython or CPython)."""
    try:
        import sys
        sys.print_exception(e)
    except AttributeError:
        import traceback
        traceback.print_exception(e)
