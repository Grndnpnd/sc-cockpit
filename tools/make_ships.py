"""Turn the ship pictures from get_ships.py into what the panel draws.

    python tools/make_ships.py                       # every ship
    python tools/make_ships.py anvl_asgard --sheet panel/shots/ships.png

Each ship becomes three SIZE x SIZE brightness layers, which the panel tints with live colours: the hull (nose up,
hologram look), the engine glow and the headlights. The glow comes from the ship's own outline: flat edges that
face backwards near the stern. The layers are zlib packed in assets/ships/panel/<name>.z, and index.json holds
the small boxes that contain the glow, so the panel only repaints those when it flickers.
assets/generic.webp stands in for a ship without a picture.
"""
import argparse
import json
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent / "assets" / "ships"
SIZE, SHIP_R, RING_R = 472, 206, 236  # the picture, the ship inside it, and where the shield ring starts


def blur(a, r):
    return np.asarray(Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), float) / 255


def fit(path):
    """Nose up, centred, as big as fits inside the shield ring. Returns brightness and coverage, 0..1."""
    im = Image.open(path).convert("RGBA").transpose(Image.Transpose.ROTATE_270)
    a = np.asarray(im)[..., 3]
    ys, xs = np.nonzero(a > 60)
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    k = SHIP_R / np.hypot(xs - cx, ys - cy).max()
    # Premultiplied, so the transparent surroundings do not darken the edges.
    px = np.asarray(im, float) / 255
    out = []
    for plane in (px[..., :3].mean(-1) * px[..., 3], px[..., 3]):
        src = Image.fromarray(plane.astype(np.float32))
        w, h = round(src.width * k), round(src.height * k)
        small = np.asarray(src.resize((w, h), Image.Resampling.LANCZOS), float)
        canvas = np.zeros((SIZE * 3, SIZE * 3))
        x0, y0 = round(SIZE * 1.5 - cx * k), round(SIZE * 1.5 - cy * k)
        canvas[y0:y0 + h, x0:x0 + w] = small
        out.append(np.clip(canvas[SIZE:SIZE * 2, SIZE:SIZE * 2], 0, 1))
    return out


def hull(lum, a):
    tone = lum / np.maximum(a, 0.02)
    lo, hi = np.percentile(tone[a > 0.9], (2, 98))
    tone = np.clip((tone - lo) / max(hi - lo, 0.05), 0, 1) * (a > 0.02)
    gy, gx = np.gradient(tone * a)
    lines = np.clip(np.hypot(gx, gy) * 2.6, 0, 1)
    gy, gx = np.gradient(blur(a, 0.7))
    rim = np.clip(np.hypot(gx, gy) * 2.4, 0, 1)
    return np.clip((0.10 + 0.46 * tone ** 1.3 + 0.55 * lines) * a + 0.75 * rim, 0, 1)


def engine_glow(a, start=0.62):
    """`start` is how far back an engine can be, from nose to stern: further with the cargo racks out, which end square too."""
    solid = a > 0.5
    ys = np.nonzero(solid.any(1))[0]
    top, bottom = ys[0], ys[-1]
    # The rearmost solid pixel of every column, and how flat the outline is there (engines end square).
    stern = np.where(solid.any(0), SIZE - 1 - np.argmax(solid[::-1], 0), -1)
    slope = np.array([np.ptp(s) if (s := stern[max(0, x - 3):x + 4]).min() >= 0 else 99 for x in range(SIZE)])
    far = np.clip((stern - (top + start * (bottom - top))) / (0.16 * (bottom - top)), 0, 1)
    power = far * np.clip((14 - slope) / 9, 0, 1)
    power[np.isin(np.arange(SIZE), np.nonzero(power > 0.3)[0], invert=True)] = 0
    # Drop slivers thinner than an engine.
    edges = np.flatnonzero(np.diff(np.concatenate(([0], (power > 0).astype(int), [0]))))
    for x0, x1 in zip(edges[::2], edges[1::2]):
        if x1 - x0 < 5:
            power[x0:x1] = 0
    glow = np.zeros((SIZE, SIZE))
    for x in np.nonzero(power)[0]:
        n = 34
        y0 = stern[x] - 3
        y1 = min(SIZE, y0 + n)
        glow[y0:y1, x] = power[x] * (1 - np.arange(y1 - y0) / n) ** 1.4
    glow = np.maximum(blur(glow, 2.2) * 1.15, blur(glow, 6) * 0.9)
    return np.clip(glow, 0, 1)


def headlights(a):
    ys = np.nonzero((a > 0.5).any(1))[0]
    top, length = ys[0], ys[-1] - ys[0]
    front = np.clip(1 - (np.arange(SIZE) - top) / (0.30 * length), 0, 1)[:, None]
    halo = np.clip(blur(a, 7) * 2.2, 0, 1) * (1 - a) * front
    gy, gx = np.gradient(blur(a, 0.7))
    return np.clip(halo * 0.75 + np.clip(np.hypot(gx, gy) * 3, 0, 1) * front, 0, 1)


def boxes(glow):
    """Tight boxes around each flame, kept inside the ring so the ring never has to be redrawn with them."""
    on = glow > 0.03
    cols = np.flatnonzero(np.diff(np.concatenate(([0], on.any(0).astype(int), [0]))))
    out = []
    for x0, x1 in zip(cols[::2], cols[1::2]):
        parts = max(1, round((x1 - x0) / 48))
        cuts = np.linspace(x0, x1, parts + 1).astype(int)
        for a, b in zip(cuts, cuts[1:]):
            rows = np.nonzero(on[:, a:b].any(1))[0]
            if not len(rows):
                continue
            y0, y1, c = rows[0], rows[-1] + 1, SIZE / 2
            while np.hypot(max(abs(a - c), abs(b - c)), y1 - c) > RING_R + 6 and y1 > y0 + 4:
                y1 -= 1
            out.append([int(a), int(y0), int(b - a), int(y1 - y0)])
    return out[:12]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*")
    ap.add_argument("--sheet", help="also save a preview of the first 12")
    args = ap.parse_args()
    out = ROOT / "panel"
    out.mkdir(parents=True, exist_ok=True)
    index_file = out / "index.json"
    index = json.loads(index_file.read_text()) if index_file.exists() and args.names else {}
    files = [p for p in [ROOT.parent / "generic.webp", *sorted((ROOT / "original").glob("*.webp"))] if not args.names or p.stem in args.names]
    sheet = Image.new("RGB", (4 * SIZE, 3 * SIZE), (2, 5, 8))
    biggest = 0
    for n, path in enumerate(files):
        lum, a = fit(path)
        glow = engine_glow(a, 0.8 if path.stem.endswith("+extended") else 0.62)
        area = boxes(glow)
        keep = np.zeros_like(glow)
        for x, y, w, h in area:
            keep[y:y + h, x:x + w] = 1
        layers = [hull(lum, a), glow * keep, headlights(a)]
        # 32 brightness steps look the same on the panel and pack much smaller.
        raw = b"".join((np.round(p * 31) * 255 / 31).astype(np.uint8).tobytes() for p in layers)
        packed = zlib.compress(raw, 9)
        biggest = max(biggest, len(packed))
        (out / f"{path.stem}.z").write_bytes(packed)
        index[path.stem] = area
        if args.sheet and n < 12:
            rgb = sum(p[..., None] * np.array(c, float) for p, c in zip(layers, ((150, 215, 235), (255, 138, 61), (255, 236, 170))))
            sheet.paste(Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)), ((n % 4) * SIZE, (n // 4) * SIZE))
    index_file.write_text(json.dumps(index, separators=(",", ":")))
    if args.sheet:
        sheet.save(args.sheet)
    print(f"{len(files)} ships, biggest {biggest} bytes, no engine glow found: {[p.stem for p in files if not index[p.stem]]}")


if __name__ == "__main__":
    main()
