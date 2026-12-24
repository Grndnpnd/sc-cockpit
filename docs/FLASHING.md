# Flash the panel

You put the firmware on once. After that, buttons, labels and values are changed on the PC, without flashing.

## The short way

1. Run `setup.ps1` first (see the [README](../README.md)); it installs the flashing tool.
2. Plug a data cable into the panel's **UART USB-C port**. With the screen facing you and the USB ports on the left,
   it is the **upper** one, nearest the ON/OFF switch. Slide the switch to ON.
3. Close `start.bat` if it is running, because only one program can use the port.
4. In PowerShell, in the project folder:

```powershell
.venv\Scripts\python.exe tools\flash.py
```

It finds the panel, checks the chip, writes the firmware and checks it. The first time that takes about two minutes, because the
speech files are large; an update takes about one. Your Wi-Fi and other settings are kept. The panel then
restarts and shows a starfield until the bridge connects.

To check it, run `start.bat --mock`: the panel should show a ship flying with made-up data.

**This replaces Elecrow's demo firmware.** To be able to go back, save a copy first (it takes several minutes):

```powershell
.venv\Scripts\python.exe tools\backup_flash.py COM5 panel\factory\factory_16MB.bin
```

Use your own port instead of `COM5`. To put it back later:

```powershell
.venv\Scripts\python.exe -m esptool --chip esp32p4 --port COM5 --baud 460800 write-flash 0x0 panel\factory\factory_16MB.bin
```

## If it doesn't work

| What you see | Try this |
|---|---|
| No panel found | Use the other USB-C port, and a cable that carries data (many only charge). In Device Manager, under Ports, look for **USB-SERIAL CH340**. If it shows as an unknown device, install [WCH's CH340 driver](https://www.wch-ic.com/downloads/CH341SER_EXE.html) |
| More than one possible port | Unplug other boards, or name the port: `tools\flash.py --port COM5` |
| Could not talk to the panel, or "access denied" | Close the bridge, Arduino and any serial monitor |
| Still can't connect | Hold **BOOT**, tap **RESET**, let go of BOOT, and run it again. In the case, both are pinholes in the back |
| It stops partway | Run it again. The chip's built-in loader can't be overwritten, so a failed flash doesn't break the panel |
| It works, but the screen stays on the starfield | That is what it shows when the bridge isn't running, or the game isn't sending data |
| Settings says the voice file is missing | Run `tools\flash.py` again: it puts back `firmware\sc-cockpit-voice.bin` |
| Wi-Fi: wrong password, or it can't find the network | It must be a 2.4 GHz network. Type the password again on the panel |
| Wi-Fi is joined, but the panel stays on the starfield without the cable | Connect the cable once with the bridge running, to pair them. Guest networks often keep devices apart: use the main one |

`tools\flash.py --verify` compares the panel with the firmware file without writing anything.

## Newer chips

The ready-made firmware is for ESP32-P4 chips **before revision 3.0**; the panel it was made on has revision 1.3. Chips
from revision 3.0 need a different build, so the tool checks and stops if yours is one. In that case, change
`board = esp32-p4` in `panel/platformio.ini` to `board = esp32-p4_r3` and
[build it yourself](DEVELOPMENT.md#build-the-firmware). Nobody has tried that yet.
