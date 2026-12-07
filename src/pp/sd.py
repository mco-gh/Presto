# The Presto's microSD card, for saving settings.
#
# Firmware v2.0.0 can freeze when a program writes to the Presto's own flash
# while the screen runs (see compat.CAN_WRITE_FLASH). The SD card is a
# separate chip on its own SPI bus, so writing there avoids that bug.
#
# Pins are from Pimoroni's examples/sd_rw.py.

import os

MOUNT = "/sd"


def mount():
    """Mount the card at /sd. Returns "/sd", or None if there's no card
    (or this isn't a Presto). Safe to call more than once."""
    try:
        os.stat(MOUNT + "/")
        return MOUNT                 # already mounted
    except OSError:
        pass
    try:
        import machine
        import sdcard
        spi = machine.SPI(0, sck=machine.Pin(34), mosi=machine.Pin(35), miso=machine.Pin(36))
        card = sdcard.SDCard(spi, machine.Pin(39))
        os.mount(card, MOUNT)
        return MOUNT
    except Exception as e:           # no card, no sdcard module, not a Presto
        print("no SD card:", e)
        return None


def write_text(path, text):
    """Write a small file so a power cut mid-write leaves the old one intact:
    write a temporary file, then swap it in. (FAT can't rename over an
    existing file, so the old one goes first; read_text() looks for the
    temporary one too.)"""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    try:
        os.remove(path)
    except OSError:
        pass
    os.rename(tmp, path)


def read_text(path):
    """The file's text, or the leftover temporary one's, or None."""
    for p in (path, path + ".tmp"):
        try:
            with open(p) as f:
                return f.read()
        except OSError:
            pass
    return None
