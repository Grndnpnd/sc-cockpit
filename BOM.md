# Parts list

| Qty | Part | Notes |
|---|---|---|
| 1 | [Elecrow CrowPanel Advance 9" ESP32-P4](https://www.elecrow.com/crowpanel-advanced-9inch-esp32-p4-hmi-ai-display-1024x600-ips-touch-screen-wifi-6-support.html) | 1024×600 IPS touch screen. From $50.90 at Elecrow (22 December 2026), also sold on Amazon. You don't need any of the add-on radio modules |
| 1 | USB-C cable that carries data | Elecrow lists a USB-A to USB-C cable in the box. It powers the panel too |
| about 435 g | PLA or PETG, main color | Shown in space gray. Weights are the slicer's totals for all four parts |
| about 25 g | Filament, second color | The keys, shown in black |
| a few grams | Filament, third color | The white marks on the keys |
| 20 | M2.6 × 10 mm self-tapping screws, pan head | 6 stand, 4 panel, 4 front, 6 base |
| 4 | [Stick-on rubber feet](https://www.amazon.com/dp/B08118NL2B), 12 to 12.7 mm (½ inch) wide, about 2.5 mm tall | They keep the stand from sliding when you tap |

Tools: a small Phillips screwdriver, and a 3D printer with at least a 250 × 170 mm bed. The front needs a printer that can
change filament for the three colors; it also works in one color.

## Optional: a battery

You don't need one: the panel runs from the USB cable. With one it also works without a cable, over Wi-Fi.

- **Type:** one 3.7 V lithium polymer cell with its own protection circuit and a **PH 2.0 mm** 2-pin plug. A smaller 1.25 mm
  plug doesn't fit.
- **Size:** the bay in the base of the case takes a cell of up to 110 × 60 × 12 mm, but **we don't recommend one that big**.
  We tried it, and the board charges it very slowly, even with the panel switched off. A smaller cell fills sooner; pad it so it
  can't slide around. We haven't tested a smaller one yet.
- **Socket:** of the two sockets at the USB end of the board's bottom edge, the **inner** one is for the battery. The other is
  for a speaker.
- **Check plus and minus first.** Sellers wire these plugs both ways round. Compare the wires with the + and − printed on the
  board; the wrong way round can destroy the board.

For sound, plug in the speakers that come with the panel.
