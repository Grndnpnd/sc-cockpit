"""Packs the speech models the panel uses into firmware/sc-cockpit-voice.bin (developers only).

    python tools/make_voice.py path/to/srmodels.bin

srmodels.bin is Espressif's own pack: framework-arduinoespressif32-libs/esp32p4_es/esp_sr in PlatformIO's packages. This
keeps its English command model and swaps its wake word for the one in panel/models ("Computer").
"""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WAKE = ROOT / "panel" / "models" / "wn9_computer_tts"
OUT = ROOT / "firmware" / "sc-cockpit-voice.bin"


def unpack(data: bytes) -> dict[str, dict[str, bytes]]:
    count, at, models = struct.unpack_from("<I", data)[0], 4, {}
    for _ in range(count):
        name, files = data[at:at + 32].split(b"\0")[0].decode(), struct.unpack_from("<I", data, at + 32)[0]
        at += 36
        models[name] = {}
        for _ in range(files):
            start, size = struct.unpack_from("<II", data, at + 32)
            models[name][data[at:at + 32].split(b"\0")[0].decode()] = data[start:start + size]
            at += 40
    return models


def pack(models: dict[str, dict[str, bytes]]) -> bytes:
    start = 4 + sum(36 + 40 * len(files) for files in models.values())
    head, body = struct.pack("<I", len(models)), b""
    for name, files in models.items():
        head += name.encode().ljust(32, b"\0") + struct.pack("<I", len(files))
        for file, data in files.items():
            head += file.encode().ljust(32, b"\0") + struct.pack("<II", start + len(body), len(data))
            body += data
    return head + body


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raw = Path(sys.argv[1]).read_bytes()
    models = unpack(raw)
    if pack(models) != raw:
        sys.exit("Espressif changed the file's layout. Compare with movemodel.py / pack_model.py in espressif/esp-sr.")
    keep = {name: files for name, files in models.items() if name.startswith("mn") or name == "fst"}
    keep[WAKE.name] = {f.name: f.read_bytes() for f in sorted(WAKE.iterdir())}
    OUT.write_bytes(pack(keep))
    print(f"{OUT.name}: {', '.join(keep)}, {OUT.stat().st_size} bytes")


if __name__ == "__main__":
    main()
