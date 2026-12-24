# How it works

```
StarCitizen.exe  <-- gRPC 127.0.0.1:2942 -->  bridge (PC, Python)  <-- USB, or Wi-Fi -->  panel (ESP32-P4)
                                                      |
                                                      +-- http://127.0.0.1:8765/  the same data in a browser
```

The panel only draws. The bridge works out every value and sends short, ready-to-draw messages, so most changes need no
flashing.

| Folder | What is in it |
|---|---|
| `bridge/` | `bridge.py` talks to the game and serves the browser page. `serial_panel.py` drives the panel, `panel_link.py` is the cable and Wi-Fi, `callouts.py` decides the sounds. `buttons.json` holds the buttons and voice commands |
| `dashboard/` | The browser page and the live checklist |
| `panel/` | The panel's firmware: Arduino, LVGL 9.5, PlatformIO |
| `firmware/` | The firmware and the speech models, ready to flash |
| `assets/sounds/` | The alarms and spoken lines as .wav |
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
- There is no direct missile mode action, so the panel's mode button steps with `v_operator_mode_cycle_forward`, and the
  spoken "missile mode" goes to SCM and steps until MISSILE comes up (`Hub.to_mode` in `bridge/bridge.py`).
- Nothing on the list fires guns, launches missiles or drops decoys or noise.
- `v_ifcs_vector_decoupling_on` makes the ship COUPLED and `_off` makes it decoupled, the opposite of the name (12-22).
- `v_set_flight_mode` answers OK but does nothing in SCM: FLIGHT has only ever shown up in NAV, and guns mode (COMBAT) is the
  plain mode in SCM (12-23). So the bridge sends `v_set_guns_mode` for it there.
- Weapon settings are refused (FILTERED) in scan mode, scan buttons work only in scan mode, and VTOL needs the engines on.
- Which tabs the panel shows is decided in `bridge/tabs.py` from your seat, the ship's mode, shots and hits.
  `tools/tabs_test.py` checks it. The corner button (`@role`) sets who the tabs are for; it is not a game action.
- In a turret seat the crew role is CREW, a `turret` part appears and `weapons` lists that turret's guns. Taking control
  of a remote turret is not reported.
- Out of a seat the game sends no ship data at all, and nothing about standing at an engineering panel.
- Nothing is sent about your target, missiles left or power levels, and no action changes the weapon group.
- Jump points: the game's own key is "Jump Drive - Request Jump", but it isn't among the 191 actions. The only quantum one is
  `v_toggle_qdrive_engagement`; whether that opens a jump point hasn't been tried. Opening one and flying through (Nyx to Stanton, 12-23) sent no event and
  `quantum_travel` stayed IDLE; only the quantum fuel fell, for about 75 seconds.
- Not sent: pitch and roll, rock and laser values, cargo. Scanning ore with a Constellation sent nothing about the rock (12-22).
  Neither did 19 minutes in mining mode in a Hyun (12-23): the schema has mining and scanning only as names of modes.
- Door locks: `v_toggle_all_doorlocks`, `v_lock_all_doors` and `v_unlock_all_doors` all answer OK, but `lock_state`
  stayed UNLOCKED (12-22, Constellation Centaurus). Whether the doors really lock is not known.
- `intoxication_level` is a whole number, not the percentage: 0 while the game showed 35%, then 1 at about 50%, when vision went
  blurry (12-22). Higher levels not seen yet.
- Not known: which shield face is which. The panel draws them front first, then clockwise, which is a guess.
- The `misl` light is steady red while somebody has a missile lock on you and flashes red while a missile is on its way (12-23).
  Four or five missiles that missed earlier did not move it at all. `hit` flashes red for about a second with each hit.
- `DOWNED` is not sent when you are downed (12-23): `health.current` goes to 0, climbs again when somebody revives you, or
  `DEAD` follows, 18 seconds later in that test. The bridge works out "downed" and "revived" from the health.
- Also not known: when `RESPAWN` is sent. Deaths by the backspace key, a fall and bleeding out sent `DEAD` but not that.

After a game patch, `tools\update_proto.py` (part of `setup.ps1`) reads the schema again. The bridge prints a line if the
game sends a field that the schema doesn't have.

## The link

The messages are the same on both links: one JSON object per line. `panel/src/link.h` describes the Wi-Fi side: the panel
waits on port 2950, the bridge finds it by broadcast and connects out, so Windows needs no firewall rule. Frames are
AES-256-GCM. The key comes from `bridge/panel_key.txt` and goes to the panel over USB only. The bridge uses USB whenever a
panel answers there, looks for the cable every second while on Wi-Fi, and switches back when it returns.

## Voice and sound

- Speech runs on the panel with Espressif's ESP-SR: WakeNet9 for "Computer" and MultiNet7 for the phrases, about 3 MB in
  their own part of the flash (`tools/make_voice.py`). The phrases come from `bridge/buttons.json` each time the bridge connects.
- "Computer" is recognized only once it is over, so the last 1.4 s of sound is replayed to the phrase model. That is why
  you can say it all in one breath, and why every phrase is taught both with and without "Computer" in front.
- How sure it must be of "Computer" is `s_wakeAt` in `voice.cpp`. Measured with five recorded voices: at 0.45 and 0.60 it heard
  every "Computer", at 0.64 about 17 of 20, at 0.75 none. Words that sound alike ("commuter", "compute", "Cooper") woke it in
  17 of 60 clips at 0.45 and in 10 at 0.60.
- The microphone is ignored while the panel plays a sound, except the chirp after "Computer": people start talking during it.
- The chip's own memory is small, and the Wi-Fi radio needs about 60 KB of it or it doesn't start. So the buttons, texts
  (`BIG_MEMORY_FROM` in `board.h`) and speech models live in the 32 MB chip. The `heap` value in the panel's hello is what is left:
  about 85 KB with Wi-Fi and voice both on. The flight page draws at about 22 frames a second, or about 12 to 15 while voice
  commands are on.
- To hear how the speaker really sounds, send the panel `{"t":"rec","n":"gear_up"}` with voice commands on: it plays that sound and
  sends back 3 s of its own microphone (16 kHz, 16 bit) after a line `>REC bytes milliseconds`.
- `tools/make_sounds.py` packs the sounds. To change one, replace its .wav in `assets/sounds` and rebuild.

## Test without the game

Close the bridge before you use the panel tools: they need the same port.

| Command | What it does |
|---|---|
| `start.bat --mock` | Runs everything on made-up data |
| `tools\panel_test.py` | Touches everything on the real panel and checks what it sends |
| `tools\panel_shot.py out.png --mock 5 --page 1` | Saves what the panel is drawing. `--tap x,y` touches it, `--mode missile` opens that mode's tab, `--perf 5` times it |
| `tools\tabs_test.py` | Checks which tabs appear for each seat and mode. Needs no panel |
| `tools\link_test.py` | Checks the encryption, pairing and the change between USB and Wi-Fi with a pretend panel. Needs no panel |
| `tools\sounds_test.py` | Checks which sounds play and when. Needs no panel |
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
- The rest of the board: speaker amplifiers on I2S pins 22, 21, 23 (switch on GPIO 30, on when low), PDM microphone on 24 and
  26, and Wi-Fi through an ESP32-C6 on SDIO pins 18, 19, 17, 16, 15, 14, 32.
- The battery is measured by a helper chip at I2C 0x2F: registers 4 to 7 millivolts, 8 percent, 9 state (1 charging, 2 full,
  3 not charging, so running on the battery or on a USB port too weak to charge it). On a PC's USB port the battery charged with the
  screen at 70% or less and not at 85% or more. Read one register at a time and never write to it.
- Sleep (`panel/src/sleep.cpp`): the power switch is a slide switch that software can't turn off, and the touch chip's signal is on
  GPIO 42, which can't wake the chip from deep sleep. So the panel restarts into naps of 0.15 s of light sleep and looks at the touch
  chip in between. `{"t":"sleep","s":20}` sleeps for 20 s and reports how it went.
- `tools/flash.py` never writes 0x9000 to 0xE000, where the settings are.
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
