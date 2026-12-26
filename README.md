# SC Cockpit

A 9-inch touch panel for Star Citizen. It shows live ship data and presses ship buttons through the game's own telemetry
service. USB or Wi-Fi, sounds, voice commands, and a 3D-printed desk case.

[![Demo](docs/img/demo.gif)](https://github.com/Grndnpnd/sc-cockpit/raw/main/docs/demo.mp4)

| | |
|---|---|
| ![Flight](docs/img/screen-flight.png) | ![Ship](docs/img/screen-ship.png) |
| ![Mining ship](docs/img/screen-ship-mining.png) | ![Combat](docs/img/screen-combat.png) |
| ![Pilot](docs/img/screen-pilot.png) | ![The case](docs/img/case-front.jpg) |

Screens show made-up flight data.

## Features

- **Tabs follow the game.** Flight, Ship, Combat, Turret, Scan and Pilot open and close with your seat, mode and situation.
  New to the game? See the [glossary](docs/GLOSSARY.md).
- **254 ship pictures** with shields, hull, doors, gear, lights and engines. Tap a part to switch it.
- **Buttons fit the ship:** mining, salvage, refuelling, cargo, combat, ground vehicles.
- **Warnings** for missile locks, missiles, shields, hull and engines, on every page.
- **Pilot page:** vitals, helmet, contract, events, and aUEC earned per session and per hour.
- **Sounds and voice commands.** Say "Computer", then "gear up" or "missile mode". Recognized on the panel, no cloud. Turn
  it on under the gear, Voice commands; the panel lists every phrase there.
- **Second tap** for anything dangerous: eject, self-destruct, jettison, engines or power off.

## Requirements

- The panel and case parts in [BOM.md](BOM.md). No soldering.
- Windows, Star Citizen 5.0 or newer, [Python](https://www.python.org/downloads/) 3.10 or newer.

## Install

1. Download or clone this repository.
2. In its folder, right-click, choose **Open in Terminal**, and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File setup.ps1
   ```

   It takes a few minutes and ends with "Ready." If it can't find the game, set `$env:SC_LIVE_DIR = "D:\Games\StarCitizen\LIVE"` first.
3. [Flash the panel](docs/FLASHING.md).
4. In the game's Options, turn on **Game Telemetry** and **Trigger Actions**.
5. Run `start.bat`. Use `start.bat --mock` to try it without the game.
6. [Print the case](case/README.md).

Run `setup.ps1` again after a game patch.

**Wi-Fi:** connect once by USB with the bridge running, then tap the gear and choose a 2.4 GHz network. USB is used whenever
it is plugged in.

## Configure

Buttons and voice phrases are in `bridge/buttons.json`. Restart the bridge after a change; no flashing needed. Icon names are
in `bridge/serial_panel.py`, action names in `bridge/actions_live.json`.

## Limits

The game's service has no data on your target, missile count, cargo or scan results, and no actions for firing, missiles,
decoys or jump points. A self-destruct started with a key can't be seen either.

Not yet tried in the game: tankers, ground vehicles, docking and folding wings. Door lock buttons are accepted, but the game
never reports the doors as locked.

## Privacy

Data stays between your PC and the panel, encrypted over Wi-Fi. The microphone is off until you turn on voice commands. The
bridge reads the telemetry passphrase and `Game.log` from your game folder and sends them nowhere. The Wi-Fi password is stored
unencrypted on the panel.

## Docs

[Glossary](docs/GLOSSARY.md) · [Flashing](docs/FLASHING.md) · [Development](docs/DEVELOPMENT.md) ·
[Telemetry notes](docs/TELEMETRY.md) · [Parts](BOM.md) · [Case](case/README.md)

## License

GPL-3.0, see [CREDITS.md](CREDITS.md). Unofficial fan project, not affiliated with Cloud Imperium. Star Citizen®, Roberts Space
Industries® and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC.
