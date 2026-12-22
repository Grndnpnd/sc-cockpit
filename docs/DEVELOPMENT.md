# How it works

```
StarCitizen.exe  <-- gRPC 127.0.0.1:2942 -->  bridge (PC, Python)  <-- USB serial -->  panel (ESP32-P4)
                                                      |
                                                      +-- http://127.0.0.1:8765/  the same data in a browser
```

The panel only draws. The bridge works out every value and sends short, ready-to-draw messages, so most changes need no
flashing.

| Folder | What is in it |
|---|---|
| `bridge/` | `bridge.py` talks to the game and serves the browser page. `serial_panel.py` drives the panel. `buttons.json` holds the buttons |
| `dashboard/` | The browser page and the live checklist |
| `panel/` | The panel's firmware: Arduino, LVGL 9.5, PlatformIO |
| `firmware/` | The firmware, ready to flash |
| `tools/` | Setup, flashing and testing |
| `vendor/` | `make_proto.py`, which reads the telemetry schema out of the game |
| `case/` | The printed case |

## The game's telemetry service

Seen in LIVE 5.0.205:

- The service is `sc.game.telemetry.v1.GameTelemetryService` on `127.0.0.1:2942`, with three calls: `TelemetryStream`,
  `ListTriggerableActions` and `TriggerGameAction`.
- It is off by default. Turn it on in Options, or with these lines in `LIVE\user.cfg`:

  ```
  grpc.client.server.enabled = 1
  grpc.client.server.port = 2942
  server.game.telemetry.enabled = 1
  server.game.telemetry.trigger.actions.enabled = 1
  ```

- Calls carry `authorization: Bearer <passphrase>`. The game makes the passphrase and saves it in
  `LIVE\user\client\0\Profiles\default\attributes.xml`. The bridge reads it from there, or from `$SC_TELEMETRY_PASSPHRASE`.
- About 19 frames a second arrive, each a full snapshot. A missing section means "does not apply now", such as the ship
  when you are on foot.
- Only listed actions can be pressed: 191 in 17 groups.
- `game.debug` (FPS, ping, server) has its own switch in Options, `server.game.telemetry.debug.displayinfo`.
- Not sent: pitch and roll, rock and laser values, cargo.
- Not known: which shield face is which. The panel draws them front first, then clockwise, which is a guess.
- Also not known: when the `RESPAWN` and `DOWNED` events are sent. A death by the backspace key sent `DEAD` but neither of those.

After a game patch, `tools\update_proto.py` (part of `setup.ps1`) reads the schema again. The bridge prints a line if the
game sends a field that the schema doesn't have.

## Test without the game

Close the bridge before you use the panel tools: they need the same port.

| Command | What it does |
|---|---|
| `start.bat --mock` | Runs everything on made-up data |
| `tools\panel_test.py` | Touches everything on the real panel and checks what it sends |
| `tools\panel_shot.py out.png --mock 5 --page 1` | Saves what the panel is drawing. `--tap x,y` touches it, `--perf 5` times it |
| `tools\fake_game.py` | A stand-in for the game's service on port 2943 |

Run the `tools\` ones with `.venv\Scripts\python.exe`.

## Test with the game

- `http://127.0.0.1:8765/check` lists things to do in the game. The bridge ticks them off as the game sends the matching data.
- `tools\sweep.py parked` presses the safe ship buttons one by one and puts the settings back. **Land first and sit in the
  pilot seat:** it switches the ship's power off and on.
- `tools\capture.py --label ship` records 30 seconds of raw data and never presses anything.

Recordings go to `captures\`, which git ignores because they can include your player name.

## Build the firmware

You need [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html) with `pio` on your PATH. The
first build downloads the ESP32-P4 tools and takes a while. Then, with the bridge closed:

```powershell
.venv\Scripts\python.exe tools\flash.py --build
```

This builds `panel/`, copies the result to `firmware/sc-cockpit-panel.bin` and flashes it.

Good to know:

- The board has a rev 1.3 chip, 16 MB flash, 32 MB PSRAM, an EK79007 screen over MIPI-DSI and GT911 touch at 0x5D. The pins
  are in `panel/src/board.cpp`.
- The serial link runs at 921600 baud, but flashing at that speed loses bytes, so the tools flash at 460800.
- DTR and RTS are the board's reset and boot lines. Open the port with both off.
- Keep `LV_DRAW_SW_CIRCLE_CACHE_SIZE` high. With LVGL's default of 4, arcs draw slowly.
- Fonts and icons are made by `tools/make_fonts.sh` with `lv_font_conv`.

## Ship pictures

`tools\get_ships.py` downloads a top view of every ship from FleetYards.net and skips the ones you have.
`tools\make_ships.py` turns each into three layers: hull, engine glow and headlights. Engine positions are worked out from
the ship's outline, so they are approximate. A ship without a picture gets a generic one.
