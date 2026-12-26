# The case

Four printed parts that hold the panel at a 25° lean, about 180 mm tall. The keys around the screen are decoration.

| Back | Parts |
|---|---|
| ![Back](../docs/img/case-back.jpg) | ![Parts](../docs/img/case-exploded.jpg) |

## Print

- **`3mf/`** is for an Elegoo Centauri Carbon 2 in ElegooSlicer: colors and settings are already in the files.
- **`stl/`** is for any other printer. The front is three files (body, keys, marks). Load them together **as one object with
  several parts**, so they stay lined up, and give each its color.

| Part | Files | Time* | Filament* |
|---|---|---|---|
| 1. Front | `mfd_1_bezel` (body, keys, marks) | 2 h 24 min | 74 g |
| 2. Shell | `mfd_2_tub` | 3 h 05 min | 100 g |
| 3. Stand | `mfd_3_stand` | 3 h 51 min | 159 g |
| 4. Base | `mfd_4_base_tray` | 2 h 35 min | 124 g |

*ElegooSlicer's estimate on a Centauri Carbon 2.

Settings: 0.4 mm nozzle, 0.2 mm layers, 3 walls, 15% grid infill, **no supports**. Print each part the way it lies in the
file. The front is 246 mm wide.

**Print the front first** and lay it on the panel, USB ports on the left. The whole picture should be visible with an even gap.

## Assemble

You need 20 screws (M2.6 × 10 mm self-tapping, pan head). Stop when they are snug.

1. Screw the shell to the stand, from inside the shell (6 screws).
2. Lay the panel on the four posts in the shell, glass towards you and USB ports on the left. Screw it down (4 screws).
3. Put the front on (4 screws from the front).
4. Close the bottom with the base (6 screws from below) and stick on the four rubber feet.
5. Plug the USB cable into the port marked **PC** on the back.

On the back:

- **ON / OFF** is the power switch: up is on. When off with USB plugged in, a battery still charges.
- **PC** and **USB2** point to the two USB ports.
- **BOOT** and **RESET** are pinholes for a paper clip.

The bay in the base is for an [optional battery](../BOM.md#optional-a-battery).

## Modify

`source/build_mfd.py` builds every part in Blender 5.2, with all sizes at the top (`LEAN` is the lean angle). It checks the
parts against the panel's dimensions in `source/ref/board_boxes.json` and writes new files to `source/stl/`.

```powershell
blender.exe -b --python case\source\build_mfd.py
```
