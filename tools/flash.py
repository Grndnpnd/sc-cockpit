"""Put the firmware on the panel. Close the bridge first: it holds the USB port.

    python tools/flash.py                 # the ready-made firmware in firmware/
    python tools/flash.py --port COM5     # if the panel is not found by itself
    python tools/flash.py --verify        # only compare the panel with the file, writes nothing
    python tools/flash.py --build         # build it from panel/ first (docs/DEVELOPMENT.md)
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from serial.tools import list_ports

ROOT = Path(__file__).resolve().parent.parent
IMAGE = ROOT / "firmware" / "sc-cockpit-panel.bin"
VOICE, VOICE_AT = ROOT / "firmware" / "sc-cockpit-voice.bin", 0x810000  # the speech models: large, and they rarely change
SETTINGS = 0x9000, 0xE000  # your Wi-Fi and other choices live here: never written
CH340 = 0x1A86  # maker id of the USB chip on the Elecrow board
BAUD = "460800"  # the chip loses bytes at 921600 on long transfers


def esptool(port, *args, show=True):
    cmd = [sys.executable, "-m", "esptool", "--chip", "esp32p4", "--port", port, "--baud", BAUD, *args]
    if show:
        return subprocess.run(cmd).returncode
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return run.returncode, run.stdout + run.stderr


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--build", action="store_true")
    args = ap.parse_args()

    if args.build:
        if subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(ROOT / "panel" / "build.ps1"), "run"]).returncode:
            sys.exit("The build failed.")
        shutil.copyfile(ROOT / "panel" / ".pio" / "build" / "panel" / "firmware.factory.bin", IMAGE)

    ports = [args.port] if args.port else [p.device for p in list_ports.comports() if p.vid == CH340]
    if not ports:
        sys.exit("No panel found. Use the USB-C port nearest the ON/OFF switch, a cable that carries data, and check "
                 "that Device Manager shows a 'USB-SERIAL CH340' port.")
    if len(ports) > 1:
        sys.exit(f"More than one possible port: {', '.join(ports)}. Say which with --port.")
    port = ports[0]

    code, text = esptool(port, "chip-id", show=False)
    if code:
        sys.exit(f"{text.strip()}\n\nCould not talk to the panel on {port}. Close the bridge and any serial monitor. If it "
                 "still fails, hold BOOT, tap RESET, let go of BOOT and try again.")
    rev = re.search(r"revision v(\d+)\.(\d+)", text)
    print(f"Found an ESP32-P4{f' revision {rev[1]}.{rev[2]}' if rev else ''} on {port}.", flush=True)
    if rev and int(rev[1]) >= 3:
        sys.exit("This firmware is for chips before revision 3.0 and will not start on yours. "
                 "See 'Newer chips' in docs/FLASHING.md.")
    with tempfile.TemporaryDirectory() as tmp:
        image, parts = IMAGE.read_bytes(), []
        for i, (start, end) in enumerate(((0, SETTINGS[0]), (SETTINGS[1], len(image)))):
            piece = Path(tmp) / f"part{i}.bin"
            piece.write_bytes(image[start:end])
            parts += [hex(start), str(piece)]
        voice = [hex(VOICE_AT), str(VOICE)]
        if args.verify:
            done = esptool(port, "verify-flash", *parts, *voice)
        else:
            same = esptool(port, "verify-flash", *voice, show=False)[0] == 0
            print("Voice file: already there." if same else "Voice file: writing it too, which takes about a minute.", flush=True)
            done = esptool(port, "write-flash", *parts, *([] if same else voice))
    if done:
        sys.exit("\nThat did not finish. It is safe to run it again.")
    print("\nThe panel has this firmware." if args.verify else "\nDone. The panel restarts and shows the starfield.")


if __name__ == "__main__":
    main()
