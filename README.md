# SC Cockpit

A 9-inch touch panel for Star Citizen that shows what your ship is doing and presses its buttons for you. It uses the
game's own telemetry service, plugs into your PC with one USB cable, and sits on your desk in a 3D-printed case styled
after a fighter jet's MFD.

[![The panel in flight, taking hits and changing ships](docs/img/demo.gif)](https://github.com/Grndnpnd/sc-cockpit/raw/main/docs/demo.mp4)

**[Download the full demo](https://github.com/Grndnpnd/sc-cockpit/raw/main/docs/demo.mp4)** (79 seconds, 3.5 MB, no sound). It is the panel's own screen code running on a PC with made-up
flight data, inside a render of the case: see [what has been tested](#what-has-been-tested).

![The panel in its case](docs/img/case-front.jpg)

| Flight | Ship |
|---|---|
| ![Flight page](docs/img/screen-flight.png) | ![Ship page](docs/img/screen-ship.png) |
| **Ship, in a mining ship** | **Pilot** |
| ![Mining buttons](docs/img/screen-ship-mining.png) | ![Pilot page](docs/img/screen-pilot.png) |
| **Combat, with missiles up** | **Scan** |
| ![Combat tab](docs/img/screen-combat.png) | ![Scan tab](docs/img/screen-scan.png) |

The pictures and the video use made-up flight data. The video is from before the Combat, Turret, Mining, Salvage and Scan
tabs were added.

**The tabs follow what you are doing.** They come and go with your seat and the ship's mode, so you only see what you can use:

- **Flight:** speed, heading, altitude and G graphs, fuel, warning lights, 16 buttons, a slider to engage quantum, and
  buttons to switch between SCM and NAV and to step through guns, missiles and scan. In space it says IN SPACE instead of
  an altitude.
- **Combat:** opens when you go to missiles, fire or get hit. Your shields, hull, guns and countermeasures, with the weapon
  settings.
- **Turret:** takes Combat's place in a gunner's seat, with that turret's guns and the buttons to enter remote turrets.
- **Mining, Salvage, Scan:** open when the ship goes into that mode.
- **Ship:** a picture of the ship you are flying, with shields around it. Touch parts of the ship to switch them.
  Mining and salvage ships get their own set of buttons.
- **Pilot:** heartbeat, vitals, whether your helmet is on, current contract and aUEC earned this session.
- **All:** the actions the game lets other programs press (191 in LIVE 5.0), without the groups that can't work where you
  are.
- **The corner button** (top left) picks who the tabs are for: automatic, pilot, gunner, crew, or everything.
- **A second tap** is always needed for eject, self-destruct, emergency exit and jettison, and for the power and engine
  switches on the Flight, Ship and Combat pages.

The game doesn't share anything about your target, your missiles (type or number) or what a scan finds, so the panel can't
show those.

## What you need

- The parts in [BOM.md](BOM.md): one ready-made touch panel, some filament, screws and rubber feet. No soldering.
- A Windows PC with Star Citizen 5.0 or newer.
- [Python](https://www.python.org/downloads/) 3.10 or newer.

## Set it up

**1. Get the files.** Press **Code > Download ZIP** at the top of this page and unpack it, or clone the repository.

**2. Run the setup** in PowerShell, in the folder you just made:

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

This installs the Python packages, reads the telemetry schema from your own copy of the game, and downloads the ship
pictures from [FleetYards.net](https://fleetyards.net). If it can't find the game, point to it and run setup again:

```powershell
$env:SC_LIVE_DIR = "D:\Games\StarCitizen\LIVE"
```

**3. Flash the panel:** follow [docs/FLASHING.md](docs/FLASHING.md). The firmware is ready-made, so it is one command.

**4. Turn on telemetry in the game.** In **Options**, turn on **Game Telemetry**, and **Trigger Actions** if you want the
buttons to work. Leave "Local Services Access" on local only.

**5. Double-click `start.bat`** and play. The panel wakes up when the game sends data. No game running? `start.bat --mock`
shows made-up data. The same screen is also in your browser at <http://127.0.0.1:8765/>.

**6. Print the case:** see [case/README.md](case/README.md).

After a game patch, run `setup.ps1` again.

## Change the buttons

The buttons on every page but All are in `bridge/buttons.json`: the game's action name, a label, an icon and an optional
light. Add `"confirm": true` to ask for a second tap. Edit it and restart the bridge; there is nothing to flash. The icon names are listed in
`bridge/serial_panel.py`, and the action names in `bridge/actions_live.json`.

## What has been tested

| | |
|---|---|
| Panel, touch and buttons | On the real panel, with made-up game data |
| Flying with it: Flight, Ship and Pilot pages, SCM and NAV, a quantum jump, landing gear, VTOL, doors, missile and scan modes, the helmet light | In LIVE 5.0.205, one evening in a Constellation Centaurus |
| Combat opening by itself when you fire or get hit, the Turret tab, the corner button | **Not in the game yet.** Only with made-up data and recorded flights |
| Mining and salvage ships, ground vehicles, docking, eject | **Not in the game yet** |
| Door locks | The buttons are accepted, but the game kept reporting the doors as unlocked |
| The case | **Not printed yet.** Checked on the computer against the panel maker's 3D model |

If you get there first, please open an issue and say how it went.

## Your data

Everything stays on your PC: the panel is on a USB cable, and the bridge only listens to your own computer unless you
start it with `--host`. The game protects telemetry with a passphrase; the bridge reads it from your game profile and
never shows, stores or sends it anywhere except to the game. To know whether your helmet is on, the bridge also reads
the game's own log file, `Game.log`, because telemetry doesn't say. While connected, the bridge keeps a record of the
values it has seen in `captures/live-check/`. That can include your player name, so look before you share it.

## More

- [How it works, building the firmware, testing](docs/DEVELOPMENT.md)
- [License and credits](CREDITS.md): GPL-3.0

This is an unofficial fan project, not affiliated with Cloud Imperium. Star Citizen®, Roberts Space Industries® and
Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC.
