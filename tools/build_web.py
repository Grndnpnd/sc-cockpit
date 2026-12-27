"""Builds web/panel.wasm, the panel's pages for tablets and touch monitors (developers only: the result is in the repository).

    python tools/build_web.py        needs Zig 0.17 (ziglang.org) on the PATH or in $SC_ZIG, and one build of the panel
                                     firmware, which downloads LVGL and ArduinoJson
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBS, OUT = ROOT / "panel/.pio/libdeps/panel", ROOT / "web/obj"
OTHER_CHIPS = re.compile(r"/src/(drivers/|draw/(dma2d|espressif|eve|nanovg|nema_gfx|nxp|opengles|renesas|sdl|sw|vg_lite)/)")
ZIG = os.environ.get("SC_ZIG", "zig")
FLAGS = ["-target", "wasm32-wasi", "-O2", "-w", "-DLV_CONF_INCLUDE_SIMPLE", "-fno-exceptions", "-fno-rtti",
         *(f"-I{p.as_posix()}" for p in (ROOT / "web/src/shim", ROOT / "web/src", LIBS / "lvgl", LIBS / "ArduinoJson/src", ROOT / "panel/src"))]


def zig(what: str, *arguments) -> None:
    file = OUT / "arguments.txt"  # the list is too long for a command line
    file.write_text("\n".join(f'"{Path(a).as_posix() if isinstance(a, Path) else a}"' for a in arguments))
    for attempt in range(3):  # a virus scanner that holds a file makes a build fail now and then
        done = subprocess.run([ZIG, what, f"@{file}"], capture_output=True, text=True)
        if done.returncode == 0:
            return
    sys.exit(done.stderr[-4000:])


def main() -> None:
    if not (LIBS / "lvgl").exists():
        sys.exit("Build the panel firmware once first (docs/FLASHING.md): that downloads LVGL.")
    OUT.mkdir(exist_ok=True)
    fonts = []
    for font in sorted((ROOT / "panel/src/assets").glob("*.c")):  # with our own function, which remembers the letter
        fonts.append(OUT / (font.stem + ".o"))
        zig("cc", *(f for f in FLAGS if f != "-fno-rtti"), "-Dlv_font_get_glyph_dsc_fmt_txt=web_glyph", "-c", "-o", fonts[-1], font)
    lvgl = [f for f in sorted((LIBS / "lvgl/src").rglob("*.c")) if not OTHER_CHIPS.search(f.as_posix())]
    pages = [ROOT / "panel/src" / n for n in ("ui.cpp", "ui_more.cpp", "ui_spots.cpp", "widgets.cpp")] + sorted((ROOT / "web/src").glob("*.cpp"))
    made = ROOT / "web/panel.wasm"
    zig("c++", *FLAGS, "-mexec-model=reactor", "-s", "-Wl,--gc-sections", "-o", made, *pages, *fonts, *lvgl)
    print(f"web/panel.wasm: {made.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
