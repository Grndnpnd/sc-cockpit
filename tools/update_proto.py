"""Rebuild proto/sc_telemetry.proto and the Python stubs after a game patch.

Reads the schema straight out of StarCitizen.exe (the game need not run),
using vendor/make_proto.py (Purzifal/sc_make_proto, GPL-3.0).

    .venv\\Scripts\\python.exe tools\\update_proto.py [path\\to\\StarCitizen.exe]
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "vendor"), str(ROOT / "bridge")]
import game_files  # noqa: E402
import make_proto  # noqa: E402

exe = sys.argv[1] if len(sys.argv) > 1 else game_files.exe()
if not exe:
    sys.exit("Star Citizen was not found. Set SC_LIVE_DIR to the game's LIVE folder and run this again.")
version, text = make_proto.build(exe)
if text is None:
    sys.exit(f"No telemetry schema found in {exe}")
out = ROOT / "proto" / "sc_telemetry.proto"
out.parent.mkdir(exist_ok=True)
old = out.read_text(encoding="utf-8") if out.exists() else ""
out.write_text(text, encoding="utf-8")
subprocess.run(
    [sys.executable, "-m", "grpc_tools.protoc", f"-I{ROOT / 'proto'}",
     f"--python_out={ROOT / 'bridge'}", f"--grpc_python_out={ROOT / 'bridge'}", str(out)],
    check=True,
)
print(f"Schema for StarCitizen.exe {version}: {'changed' if text != old else 'unchanged'}")
