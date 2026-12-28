# SC Cockpit

A 9-inch touch panel for Star Citizen. It shows live ship data and presses ship buttons through the game's own telemetry
service. USB or Wi-Fi, sounds, voice commands, and a 3D-printed desk case. The same pages also run on an iPad, phone or touch
monitor.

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
- **Saved spots.** Type `/showlocation` in the game's chat, then tap a name such as Cave or Wreck. Tap the place at the top
  for your list. **Guide me back** shows the distance and marks the heading on the compass; type the command again for a new distance.
  On foot, turn until your helmet's compass reads that heading.
- **Sounds and voice commands.** Say "Computer", then "gear up" or "missile mode". Recognized on the panel, no cloud. Turn
  it on under the gear, Voice commands; the panel lists every phrase there.
- **Other screens:** use a tablet, phone or touch monitor instead of the panel, or next to it.
- **Second tap** for anything dangerous: eject, self-destruct, jettison, engines or power off.

## Requirements

- The panel and case parts in [BOM.md](BOM.md), no soldering. Or a tablet, phone or touch monitor.
- Windows, Star Citizen 5.0 or newer, [Python](https://www.python.org/downloads/) 3.10 or newer.

## Install

1. Download or clone this repository.
2. In its folder, right-click, choose **Open in Terminal**, and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File setup.ps1
   ```

   It takes a few minutes and ends with "Ready." If it can't find the game, set `$env:SC_LIVE_DIR = "D:\Games\StarCitizen\LIVE"` first.
3. [Flash the panel](docs/FLASHING.md), or skip this for a [tablet, phone or touch monitor](#tablet-phone-or-touch-monitor).
4. In the game's Options, turn on **Game Telemetry** and **Trigger Actions**.
5. Run `start.bat`. Use `start.bat --mock` to try it without the game.
6. [Print the case](case/README.md).

Run `setup.ps1` again after a game patch.

**Wi-Fi:** connect once by USB with the bridge running, then tap the gear and choose a 2.4 GHz network. USB is used whenever
it is plugged in.

## Tablet, phone or touch monitor

1. Run `start.bat` and open http://127.0.0.1:8765/screens on the PC.
2. Pick the type of screen and follow the steps. Tablets and phones connect with a QR code.

- Needs iPadOS or iOS 16.4, or a current Chrome or Edge.
- Several screens can run at once, each on its own page.
- A touch monitor on the gaming PC does not take the keyboard or stick away from the game. Run the game in Borderless.
- Voice commands need the panel or the iPad and iPhone app. Battery level is only on the panel.

### iPad and iPhone app (beta)

**[Join on TestFlight](https://testflight.apple.com/join/c3C3X1Hj)**. The same pages as an app, with voice commands. Needs iOS or
iPadOS 17 and SC Cockpit running on your PC. Add the device at http://127.0.0.1:8765/screens, then scan the code in the app.

## Configure

Buttons and voice phrases are in `bridge/buttons.json`. Restart the bridge after a change; no flashing needed. Icon names are
in `bridge/serial_panel.py`, action names in `bridge/actions_live.json`.

## Limits

The game's service has no data on your target, missile count, cargo or scan results, and no actions for firing, missiles,
decoys or jump points. A self-destruct started with a key can't be seen either. It sends place names only, no coordinates.

The way back to a saved spot works on planets and moons in Stanton, Pyro and Nyx. In space it shows the distance only.

Not yet tried in the game: tankers, ground vehicles, docking and folding wings. Door lock buttons are accepted, but the game
never reports the doors as locked.

## Privacy

Data stays between your PC and your screens. The panel's Wi-Fi is encrypted. Tablets and phones use plain HTTP on your home
network: others on it could read the flight data, but can't press buttons without the screen's key. The microphone is off
until you turn on voice commands. The panel listens only while the game is connected. The bridge reads the telemetry
passphrase and `Game.log` from your game folder and sends them nowhere. It looks at the clipboard only when something is
copied while the game is in front, and uses only what `/showlocation` copies. Saved spots stay in `bridge/spots.json`. The
Wi-Fi password is stored unencrypted on the panel.

## Docs

[Glossary](docs/GLOSSARY.md) · [Flashing](docs/FLASHING.md) · [Development](docs/DEVELOPMENT.md) ·
[Telemetry notes](docs/TELEMETRY.md) · [Parts](BOM.md) · [Case](case/README.md)

## License

GPL-3.0, see [CREDITS.md](CREDITS.md). Unofficial fan project, not affiliated with Cloud Imperium. Star Citizen®, Roberts Space
Industries® and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC.
