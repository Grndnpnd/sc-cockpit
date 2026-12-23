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
- One exception: a tracked contract's title and steps come once, when its `revision` changes (and again to a new
  connection). The bridge keeps them until then. `python tools/repairs_test.py` checks this.
- Only listed actions can be pressed: 191 in 17 groups.
- `game.debug` (FPS, ping, server) has its own switch in Options, `server.game.telemetry.debug.displayinfo`.
- In space `radar_altitude` is 3.4e38 (nothing below) and `altitude` is left out. The panel shows IN SPACE.
- Helmet on or off is not sent. `bridge/helmet.py` reads it from the game's `Game.log`, which lists every item you put on
  or move.
- There is no direct missile mode action, so the panel's mode button steps with `v_operator_mode_cycle_forward`.
- Weapon settings are refused (FILTERED) in scan mode, scan buttons work only in scan mode, and VTOL needs the engines on.
- Which tabs the panel shows is decided in `bridge/tabs.py` from your seat, the ship's mode, shots and hits.
  `tools/tabs_test.py` checks it. The corner button (`@role`) sets who the tabs are for; it is not a game action.
- In a turret seat the crew role is CREW, a `turret` part appears and `weapons` lists that turret's guns. Taking control
  of a remote turret is not reported.
- Out of a seat the game sends no ship data at all, and nothing about standing at an engineering panel.
- Nothing is sent about your target, missiles left or power levels, and no action changes the weapon group.
- Not sent: pitch and roll, rock and laser values, cargo. Scanning ore with a Constellation sent nothing about the rock (12-22).
- Door locks: `v_toggle_all_doorlocks`, `v_lock_all_doors` and `v_unlock_all_doors` all answer OK, but `lock_state`
  stayed UNLOCKED (12-22, Constellation Centaurus). Whether the doors really lock is not known.
- `intoxication_level` is a whole number, not the percentage: 0 while the game showed 35%, then 1 at about 50%, when vision went
  blurry (12-22). Higher levels not seen yet.
- Not known: which shield face is which. The panel draws them front first, then clockwise, which is a guess.
- Also not known: when the `RESPAWN` and `DOWNED` events are sent. Deaths by the
  backspace key and by a fall sent `DEAD` but neither of those.

After a game patch, `tools\update_proto.py` (part of `setup.ps1`) reads the schema again. The bridge prints a line if the
game sends a field that the schema doesn't have.

## Test without the game

Close the bridge before you use the panel tools: they need the same port.

| Command | What it does |
|---|---|
| `start.bat --mock` | Runs everything on made-up data |
| `tools\panel_test.py` | Touches everything on the real panel and checks what it sends |
| `tools\panel_shot.py out.png --mock 5 --page 1` | Saves what the panel is drawing. `--tap x,y` touches it, `--mode missile` opens that mode's tab, `--perf 5` times it |
| `tools\tabs_test.py` | Checks which tabs appear for each seat and mode. Needs no panel |
| `tools\repairs_test.py` | Checks the tracked contract, ship names and the helmet reading. Needs no panel |
| `tools\fake_game.py` | A stand-in for the game's service on port 2943 |

Run the `tools\` ones with `.venv\Scripts\python.exe`.

## Test with the game

- `http://127.0.0.1:8765/check` lists things to do in the game. The bridge ticks them off as the game sends the matching data.
- `tools\sweep.py parked` presses the safe ship buttons one by one and puts the settings back. **Land first and sit in the
  pilot seat:** it switches the ship's power off and on. It can leave proximity assist off, so check that afterwards.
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
- Changing to or from a mining or salvage ship redraws the ship picture and the All list. That takes up to 0.8 s, and a
  short tap in that time can be missed.
- DTR and RTS are the board's reset and boot lines. Open the port with both off.
- Keep `LV_DRAW_SW_CIRCLE_CACHE_SIZE` high. With LVGL's default of 4, arcs draw slowly.
- Fonts and icons are made by `tools/make_fonts.sh` with `lv_font_conv`.

## Ship pictures

`tools\get_ships.py` downloads a top view of every ship from FleetYards.net and skips the ones you have.
`tools\make_ships.py` turns each into three layers: hull, engine glow and headlights. Engine positions are worked out from
the ship's outline, so they are approximate. A ship without a picture gets a generic one.
