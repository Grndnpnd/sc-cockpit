# Development

```
StarCitizen.exe  <-- gRPC 127.0.0.1:2942 -->  bridge (Python)  <-- USB or Wi-Fi -->  panel (ESP32-P4)
                                                   |
                                                   +-- http://127.0.0.1:8765/  the same data in a browser
                                                   +-- port 8766  tablets and phones, only while one is on the list
```

The bridge works out every value and sends short messages. The panel draws them and reports touches.

| Folder | Contents |
|---|---|
| `bridge/` | `bridge.py` game link and web page, `serial_panel.py` panel, `panel_link.py` USB and Wi-Fi, `tabs.py` which tabs show, `callouts.py` sounds, `earnings.py` contracts and money, `memory.py` per-ship memory, `spots.py` saved spots and the way back, `bodies.json` where planets and moons are and how fast they turn, `screens.py` tablets, phones and touch monitors, `focus.py` keeps the game active while you touch a monitor, `buttons.json` buttons and phrases |
| `dashboard/` | Web page, and the Screens page that adds a tablet |
| `web/` | The panel's pages for a browser: `panel.wasm` is built from `panel/src/ui*.cpp`, `panel.js` draws them |
| `panel/` | Firmware: Arduino, LVGL 9.5, PlatformIO |
| `firmware/` | Ready-made firmware and speech models |
| `assets/sounds/` | Alarms and spoken lines |
| `tools/` | Setup, flashing, fonts, sounds, ship pictures |
| `vendor/` | `make_proto.py`, reads the telemetry schema from the game |
| `case/` | Printed case |

See [Telemetry notes](TELEMETRY.md) for the game's side.

## Build the firmware

Install [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html), close the bridge, then:

```powershell
.venv\Scripts\python.exe tools\flash.py --build
```

This builds `panel/`, copies the result to `firmware/sc-cockpit-panel.bin` and flashes it.

## Build the browser version

Needed after a change to the pages in `panel/src`. Install [Zig](https://ziglang.org/download/) 0.17, build the firmware once, then:

```powershell
.venv\Scripts\python.exe tools\build_web.py
```

## Link

- One JSON object per line, on USB and Wi-Fi alike. Message types are listed at the top of `panel/src/main.cpp`.
- Wi-Fi: the panel listens on port 2950 and the bridge connects to it, so no firewall rule is needed. AES-256-GCM; the key goes
  to the panel over USB only.
- USB runs at 921600 baud. Flash at 460800: faster loses bytes.
- DTR and RTS are the board's reset and boot lines. Open the port with both off.

## Panel

- ESP32-P4 rev 1.3, 16 MB flash, 32 MB PSRAM, EK79007 screen on MIPI-DSI, GT911 touch at 0x5D. Pins are in
  `panel/src/board.cpp`.
- Speaker: I2S 22, 21, 23, amplifier on GPIO 30 (low is on). Microphone: PDM 24, 26. Wi-Fi: ESP32-C6 on SDIO 18, 19, 17, 16,
  15, 14, 32.
- Battery chip at I2C 0x2F: registers 4-7 millivolts, 8 percent, 9 state. Read one at a time, never write.
- **Never stop the picture or hold the screen in reset while it has power.** It damages the screen.
- Never leave a still picture on for hours. The idle page moves for that reason.
- Touch is read in its own task: drawing a frame can take longer than a quick tap.
- Internal memory is tight: Wi-Fi needs about 60 KB of it. Large blocks go to PSRAM (`BIG_MEMORY_FROM` in `board.h`).
- Keep `LV_DRAW_SW_CIRCLE_CACHE_SIZE` high, or arcs draw slowly.
- `tools/flash.py` never writes 0x9000-0xE000, where the settings are.

## Voice and sound

- ESP-SR on the panel: WakeNet9 for "Computer", MultiNet7 for the phrases from `bridge/buttons.json`.
- The last 1.4 s of sound is replayed after "Computer", so a command can be said in one breath.
- Two or three clear words work best. Avoid phrases that sound alike.
- `s_wakeAt` in `voice.cpp` sets how sure it must be of "Computer". Lower wakes more often by mistake.
- To change a sound, replace its .wav in `assets/sounds`, run `tools/make_sounds.py` and rebuild.

## Ship pictures

`tools\get_ships.py` downloads top views from FleetYards.net. `tools\make_ships.py` turns each into three layers: hull, engine
glow and headlights. Ships without a picture get a generic one. A Hull A, B or C shows its spindles as last set from the panel.
