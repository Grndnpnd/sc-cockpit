"""Copy a panel's whole flash to a file in small pieces, each checked against the chip's own MD5.

    python tools/backup_flash.py COM13 panel/factory/factory_16MB.bin

The board's CH340K drops bytes on long reads, so this reads 128 KB at a time, skips blank areas and
reconnects when a piece fails.
"""
import hashlib
import sys
import time
from pathlib import Path

from esptool.cmds import detect_chip, run_stub

PORT, OUT = sys.argv[1], Path(sys.argv[2])
SIZE, STEP, BAUD = 16 << 20, 128 << 10, 460800
BLANK = b"\xff" * STEP
BLANK_MD5 = hashlib.md5(BLANK).hexdigest()


def connect():
    esp = run_stub(detect_chip(PORT))
    esp.change_baud(BAUD)
    esp.flash_set_parameters(SIZE)
    return esp


OUT.parent.mkdir(parents=True, exist_ok=True)
data, esp, fails, blank, start = bytearray(), None, 0, 0, time.time()
while len(data) < SIZE:
    off = len(data)
    try:
        esp = esp or connect()
        want = esp.flash_md5sum(off, STEP)
        want = want.lower() if isinstance(want, str) else want.hex()
        if want == BLANK_MD5:
            piece = BLANK
            blank += 1
        else:
            piece = esp.read_flash(off, STEP)
            if hashlib.md5(piece).hexdigest() != want:
                raise ValueError("checksum mismatch")
        data += piece
        fails = 0
        if len(data) % (1 << 20) == 0:
            print(f"{len(data) >> 20} MB ok ({time.time() - start:.0f}s, {blank} blank pieces)", flush=True)
    except Exception as err:
        fails += 1
        print(f"{off:#x}: {type(err).__name__}: {err} (try {fails})", flush=True)
        if fails >= 8:
            sys.exit("gave up")
        try:
            esp._port.close()
        except Exception:
            pass
        esp = None
        time.sleep(1)

OUT.write_bytes(data)
print(f"done: {OUT} {len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}")
esp.hard_reset()
