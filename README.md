# SC Cockpit

> [!CAUTION]
> **If your panel says firmware 0.5.1 (offered here on December 23 and 24, 2026), do not use its Sleep button.** After a long
> sleep, our own panel came back washed out white, with a ghost of the last picture, and we don't know yet if it will recover.
> Flash the firmware here again ([how](docs/FLASHING.md)): it is 0.5.0, which has no Sleep. To see your version, tap the gear on
> the panel. If your panel is asleep now, hold a finger on the screen to wake it, then use its power switch. If the screen already
> looks washed out, take all power away, USB and battery, and leave it off overnight.

A 9-inch touch panel for Star Citizen that shows what your ship is doing and presses its buttons for you. It uses the
game's own telemetry service, plugs into your PC with one USB cable (or runs on Wi-Fi from a battery), and sits on your
desk in a 3D-printed case styled after a fighter jet's MFD.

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

The pictures and the video use made-up flight data. The video is from before the Combat, Turret and Scan
tabs and the mining and salvage buttons were added.

**The tabs follow what you are doing.** They come and go with your seat and the ship's mode:

- **Flight:** speed, heading, altitude and G graphs, fuel, 16 buttons, and buttons to switch between SCM and NAV and to
  step through guns, missiles and scan. The quantum slider says what is still missing: start the engines, switch to
  NAV, spooling, aim at your destination, calibrating. In space it says IN SPACE instead of an altitude.
- **Combat:** opens when you go to missiles, fire, get hit or have a missile on you, and closes again after 45 quiet
  seconds. Your shields, hull, guns, countermeasures and boost. Buttons it shares with Flight are in the same place. In
  NAV a hit never changes the page, so the quantum slider stays where it is.
- **Turret:** takes Combat's place in a gunner's seat, with that turret's guns and the buttons to enter remote turrets.
- **Scan:** opens when a ship that isn't made for mining or salvage goes into scan mode.
- **Ship:** a picture of the ship you are flying, with shields around it. Touch parts of the ship to switch them.
  It opens when you sit down in a parked ship, and Flight takes over when you lift off, unless you picked a page yourself.
  In a mining, salvage or refuelling ship the buttons on the right follow the mode, with the
  buttons to change mode always in the same place above them. A Hull A to E gets the buttons for landing with cargo, and
  a Hull A, B or C shows its spindles in or out, as last set from the panel. While you work, the corners show your height above
  ground, speed and hydrogen, with the speed limit below; on a Hull they always do.
- **Pilot:** heartbeat, vitals, whether you are downed and for how long, whether your helmet is on, current contract and
  aUEC earned this session.
- **Rovers, hover bikes and the ATLS** get Drive and Vehicle tabs with their own buttons, and hull and shields where a ship has
  its quantum drive.
- **It fits your ship:** no VTOL button on a ship without VTOL, the maker's colour, and per ship it remembers the jobs you did,
  the page you like to fly with and who the tabs are for in each seat (in `bridge/ships.json` on your PC; delete it to start afresh).
- **All:** the actions the game lets other programs press (191 in LIVE 5.0), without the groups that make no sense
  where you are.
- **Warnings:** a missile, a missile lock, shields gone, on one side or all around, or switched off in a fight, a hull about to give, or engines that
  quit while you move take over the top bar on every page, in big letters, and are larger still on Combat. Crossing into or out of an armistice zone, or into another law's
  space, shows a line for a few seconds. The small warning lights stay dark while all is well.
- **The corner button** (top left) picks who the tabs are for: automatic, pilot, gunner, crew, or everything.
- **A second tap** is always needed for eject, self-destruct, emergency exit and jettison (they have a red edge), and for
  switching off the power, engines, shields or weapons, wherever the button is. On Flight, Combat and Ship, switching
  them back on takes one.
- **No game running, or one that hangs:** the panel shows moving stars, says why, and dims.

<details>
<summary><b>New to Star Citizen? What the words mean</b></summary>

| On the panel | Meaning |
|---|---|
| SCM / NAV | The ship's two main modes. SCM is for fighting: slower, with shields and guns. NAV is for travel: fast, shields and guns off |
| QT | Quantum travel, the long jumps between planets and stations. The QT bar is the fuel for it, H2 the fuel for normal flying |
| Spooling, calibrating | The quantum drive warming up, then lining up with the destination you picked on the Starmap |
| VTOL | Points the engines at the ground for taking off and landing, on ships that can |
| Gravity comp | The ship holds itself up near a planet instead of sinking |
| Flight ready, Start up | Switches everything on in one tap: power, engines, shields |
| ESP | Steadies your aim when the crosshair is near a target |
| G-safe | Keeps the ship from turning so hard that you black out |
| Weapons, Guns | Weapons is their power. Guns is the mode in which they fire: in NAV, or in missile, scan or work mode, they have power but do not |
| In SCM, In NAV | The mode the ship is in now. Tap it to change to the other |
| Radar ping | Sends out a pulse that shows what is around you. Others can notice it too |
| Hail target | Calls the ship you have targeted |
| Call ATC | Asks the station for a landing pad, or to open the hangar |
| LOCK ON YOU | Somebody is aiming a missile at you. Get ready to drop decoys |
| Armistice zone | A place where the game does not let anybody fire, such as around stations |
| Limiter | Holds your top speed at the limit you set with LIMIT - and LIMIT + |
| Lock gimbals | Guns point straight ahead instead of following the target |
| Stagger | Guns fire one after another instead of together |
| Decoys, noise | What you drop to throw off a missile |
| KLWE, S2 and such | In the gun list: who made the gun, and its size from 1 up |
| Lights | PWR power, WPN weapons, THR thrusters, SHLD shields, COOL coolers (LIFE when life support is off), QDRV quantum drive, RADR radar, PROX something is close, HIT you are being hit, MISL a missile or a lock. Dark is good |

</details>

**It talks and listens.** All of this is on the gear button, top left:

- **Sounds:** clicks, alarms, and a calm ship's voice for things like "Landing gear down" or "Warning. Shields down." Clicks
  and alarms, and the voice, each have their own switch, and there is a volume slider. "Missile lock" means somebody has a
  lock on you; the full alarm means one is on its way.
- **Voice commands:** say "Computer", then "gear up", "missile mode", "engage quantum drive", "lock gimbals" and so on. Off until you turn it on. The
  words are recognized on the panel itself, so no sound leaves it, not even to your PC. Voice can never eject,
  self-destruct, jettison or make an emergency exit. "Engage quantum drive" can start a jump but never stop one.
- **Server speed:** switch it on to see the game server's frame rate and your ping in the top bar.
- **Wi-Fi:** the USB cable is always used first, because it is fastest. Unplug it and the panel carries on over Wi-Fi.
- **Battery:** connect one and the panel shows its level and whether it is charging. Without one you never see any of that.

The game doesn't share anything about your target, your missiles (type or number) or what a scan finds, so the panel can't
show those. It also has no action for opening a jump point, and none for firing, launching missiles, or dropping decoys and noise,
so those stay on your own controls.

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

## Use it without the cable

1. Connect the panel by USB once while the bridge runs. That pairs the two.
2. On the panel, tap the gear, then **Choose a Wi-Fi network**, and type the password there. It must be the network your PC
   is on, and 2.4 GHz.
3. Unplug the cable. The panel needs a battery ([BOM.md](BOM.md)) or any USB charger.

A PC's USB port can't light the screen fully and charge the battery at the same time: keep the brightness at about 70% or
lower if you want it to charge. Switching the panel off charges it faster, but a big battery still takes a long time.

## Change the buttons

The buttons on every page but All are in `bridge/buttons.json`: the game's action name, a label, an icon and an optional
light. Add `"confirm": true` to ask for a second tap. Edit it and restart the bridge; there is nothing to flash. The icon names are
listed in `bridge/serial_panel.py`, and the action names in `bridge/actions_live.json`.

The voice commands are at the end of the same file, under `"voice"`. Each has one or more phrases (`"say"`) and the action to
press, a page to show, or a mode to go to (`"mode": "guns"`, `"missile"` or `"quantum"`). Two or three clear words work best; single short words get mixed up.

## What has been tested

| | |
|---|---|
| Panel, touch and buttons | On the real panel, with made-up game data |
| Flying with it: Flight, Ship and Pilot pages, SCM and NAV, a quantum jump, landing gear, VTOL, doors, missile and scan modes, the helmet light | In LIVE 5.0.205, one evening in a Constellation Centaurus |
| Combat opening by itself when you fire or get hit, the Turret tab, the corner button | **Not in the game yet.** Only with made-up data and recorded flights |
| Mining and salvage buttons, eject | In the game, in a Gatac Hyun: it accepted every mining and salvage button we pressed |
| Those buttons on the Ship page, with height, speed and hydrogen | **Not in the game yet.** Only with recorded flights |
| Buttons for the Hull series, tankers and ground vehicles, spindles, folding wings, docking, one shield side going down, the memory per ship | **Not in the game yet.** Only with made-up data |
| Voice commands | In the game: several, spoken on foot and from the pilot seat. The rest with recorded voices on the real panel. Words that sound like "Computer", such as "commuter", can still set it off |
| Wi-Fi | In the game: unplugged the cable, used buttons over Wi-Fi, plugged it back in. About 14 ms there and back |
| Sounds | Heard on the real panel in the game. The timing was checked against made-up flights and recordings of a real fight |
| Missile lock and incoming missile, shields, hull damage, being downed | From recordings of a real fight in LIVE 5.0. The game showed no warning at all for some missiles that missed |
| Battery level | On the real panel. **Without a battery: not checked yet** |
| Door locks | The buttons are accepted, but the game kept reporting the doors as unlocked |
| The case | Printed, and it fits; photos to come |

Known problem: a tap can get lost while the picture of a new ship is loading. Tap again.

If you get there first, please open an issue and say how it went.

## Your data

Everything stays between your PC and the panel. The bridge only listens to your own computer unless you start it with
`--host`. Over Wi-Fi it talks to the panel directly, encrypted with a key that the PC makes and hands over by USB cable.

- **Wi-Fi password:** stored in the panel only, but not encrypted. Press **Forget this network** before you give the panel away.
- **Microphone:** off unless you turn on voice commands. What it hears never leaves the panel.
- **The game's passphrase:** the game protects telemetry with one. The bridge reads it from your game profile and never
  shows, stores or sends it anywhere except to the game.
- **`Game.log`:** the bridge reads the game's own log file to know whether your helmet is on, because telemetry doesn't say.
- **Nothing is recorded:** the bridge passes the game's data on and does not save it.

## More

- [How it works and building the firmware](docs/DEVELOPMENT.md)
- [License and credits](CREDITS.md): GPL-3.0

This is an unofficial fan project, not affiliated with Cloud Imperium. Star Citizen®, Roberts Space Industries® and
Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC.
