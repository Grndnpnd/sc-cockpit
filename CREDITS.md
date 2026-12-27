# License and credits

SC Cockpit, including the case, is licensed under the [GNU General Public License v3.0](LICENSE).

| What | From | License |
|---|---|---|
| `vendor/make_proto.py`, reads the telemetry schema from the game | [Purzifal/sc_make_proto](https://github.com/Purzifal/sc_make_proto) | GPL-3.0 |
| `bridge/bodies.json`, where planets and moons are and how fast they turn (Nyx I is our own measurement) | [dydrmr/VerseTime](https://github.com/dydrmr/VerseTime) | GPL-3.0 |
| Oxanium, the panel's font (`panel/fonts/`, `panel/src/assets/ox*.c`) | [sevmeyer/oxanium](https://github.com/sevmeyer/oxanium) | [OFL 1.1](licenses/Oxanium-OFL.txt) |
| Material Design Icons (`panel/fonts/`, `panel/src/assets/ic*.c`) | [Pictogrammers](https://pictogrammers.com/library/mdi/) | [Apache 2.0](licenses/Apache-2.0.txt) |
| In the ready-made firmware and `web/panel.wasm`: LVGL and ArduinoJson | [lvgl.io](https://lvgl.io), [arduinojson.org](https://arduinojson.org) | MIT |
| In the ready-made firmware: Arduino core for ESP32, ESP-IDF | [Espressif](https://github.com/espressif/arduino-esp32) | LGPL-2.1, Apache 2.0 |
| Speech recognition: ESP-SR libraries (in the ready-made firmware) and models (`firmware/sc-cockpit-voice.bin`, `panel/models/`) | [espressif/esp-sr](https://github.com/espressif/esp-sr) | [Espressif MIT](licenses/ESP-SR.txt): for Espressif chips only |
| Alarms and spoken lines (`assets/sounds/`) | Made with [ElevenLabs](https://elevenlabs.io) for this project | |
| Ship pictures, downloaded by `setup.ps1` and not part of this repository | [FleetYards.net](https://fleetyards.net) | Belong to their owners |

**Permission to link with ESP-SR.** Espressif's speech libraries come without source code and may only be used on Espressif
chips. As an additional permission under section 7 of the GPL, you may combine SC Cockpit's firmware with ESP-SR and share the
result. The rest stays under the GPL.

The panel's dimensions come from Elecrow's published 3D model.

The game's telemetry schema and the FleetYards ship pictures aren't included here. Setup makes them on your PC, from your own copy of
the game and from FleetYards.

This is an unofficial fan project, not affiliated with, or endorsed by, Cloud Imperium. Star Citizen®, Roberts Space
Industries® and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC. The ships shown in the screenshots and the demo video
are Cloud Imperium's designs.
