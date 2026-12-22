"""Download the top-down picture of every ship from FleetYards.net into assets/ships/original (about 13 MB).

    python tools/get_ships.py            # only ships that are missing, so run it again after a game patch

Files are named after the class name the game sends (drak_cutlass_black.webp), which is how the bridge finds them.
"""
import json
import time
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "ships" / "original"
API = "https://api.fleetyards.net/v1/models?perPage=60&page={}"


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "sc-cockpit"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ships, page = [], 1
    while True:
        items = json.loads(fetch(API.format(page)))["items"]
        ships += items
        page += 1
        if len(items) < 60:
            break
        time.sleep(1)
    got = failed = 0
    for s in ships:
        name, view = (s.get("scIdentifier") or s["slug"].replace("-", "_")).lower(), s["media"].get("topView") or {}
        path = OUT / f"{name}.webp"
        if path.exists() or not view:
            continue
        try:
            data = fetch(view["mediumUrl"])
            if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
                raise ValueError("not a WebP picture")
            path.write_bytes(data)
            got += 1
        except (OSError, ValueError) as e:
            failed += 1
            print(f"{name}: {e}")
        time.sleep(0.25)
    print(f"{len(ships)} ships listed, {got} downloaded, {failed} failed, {len(list(OUT.glob('*.webp')))} on disk")


if __name__ == "__main__":
    main()
