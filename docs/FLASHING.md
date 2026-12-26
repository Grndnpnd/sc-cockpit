# Flash the panel

1. Run `setup.ps1` first (see the [README](../README.md)).
2. Plug a data cable into the panel's **UART USB-C port**. With the screen facing you and the USB ports on the left,
   it is the **upper** one, nearest the ON/OFF switch. Slide the switch to ON.
3. Close `start.bat`.
4. In the project folder:

```powershell
.venv\Scripts\python.exe tools\flash.py
```

It takes one to two minutes and keeps your settings. To check the result, run `start.bat --mock`: the panel shows a ship flying.
`tools\flash.py --verify` compares the panel with the firmware file.

## Back up the factory firmware

Flashing replaces Elecrow's demo. To save it first, with your own port:

```powershell
.venv\Scripts\python.exe tools\backup_flash.py COM5 panel\factory\factory_16MB.bin
```

To put it back:

```powershell
.venv\Scripts\python.exe -m esptool --chip esp32p4 --port COM5 --baud 460800 write-flash 0x0 panel\factory\factory_16MB.bin
```

## Troubleshooting

| Problem | Fix |
|---|---|
| No panel found | Use the other USB-C port, and a cable that carries data (many only charge). In Device Manager, under Ports, look for **USB-SERIAL CH340**. If it shows as an unknown device, install [WCH's CH340 driver](https://www.wch-ic.com/downloads/CH341SER_EXE.html) |
| More than one possible port | Unplug other boards, or name the port: `tools\flash.py --port COM5` |
| Could not talk to the panel, or "access denied" | Close the bridge, Arduino and any serial monitor |
| Still can't connect | Hold **BOOT**, tap **RESET**, let go of BOOT, and run it again. In the case, both are pinholes in the back |
| It stops partway | Run it again. The chip's built-in loader can't be overwritten, so a failed flash doesn't break the panel |
| The panel only shows a bouncing ship or name | The bridge isn't running, or the game isn't sending data |
| Settings says the voice file is missing | Run `tools\flash.py` again: it puts back `firmware\sc-cockpit-voice.bin` |
| Wi-Fi: wrong password, or it can't find the network | Use a 2.4 GHz network and type the password again |
| Wi-Fi is joined, but nothing shows without the cable | Connect the cable once with the bridge running, to pair them. Don't use a guest network |

## Newer chips

The ready-made firmware is for ESP32-P4 chips before revision 3.0, and the tool stops if yours is newer. For those, set
`board = esp32-p4_r3` in `panel/platformio.ini` and [build it](DEVELOPMENT.md#build-the-firmware). Untested.
