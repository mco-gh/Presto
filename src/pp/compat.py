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
    import urequests as requests
except ImportError:
    try:
        import requests
    except ImportError:  # the simulator injects its own
        requests = None

try:
    import gc

    def collect():
        gc.collect()
except ImportError:
    def collect():
        pass
