"""What the panel remembers about each ship, in bridge/ships.json on this PC: the jobs you did in it, who its tabs are
for, whether you fly it with the Flight or the Ship page, and which systems it has. Delete the file to start afresh."""

from __future__ import annotations

import json
import os
from pathlib import Path

FILE = Path(__file__).resolve().parent / "ships.json"


class Memory:
    def __init__(self, path: Path | None = FILE):
        """Without a path nothing is kept: the demo's ships are not yours."""
        self.path, self.ships, self.changed = path, {}, False
        try:
            read = json.loads(path.read_text(encoding="utf-8")) if path else {}
            self.ships = {k: v for k, v in read.items() if isinstance(v, dict)} if isinstance(read, dict) else {}
        except (OSError, ValueError):
            pass  # none yet, or damaged: start afresh

    def get(self, ship: str, key: str, default=None):
        value = self.ships.get(ship.lower(), {}).get(key, default)
        return value if default is None or isinstance(value, type(default)) else default

    def put(self, ship: str, key: str, value) -> None:
        """An empty value forgets it."""
        if not ship or self.get(ship, key) == value:
            return
        about = self.ships.setdefault(ship.lower(), {})
        if value in (None, [], ""):
            if about.pop(key, None) is None:
                return
        else:
            about[key] = value
        self.changed = True

    def save(self) -> None:
        """Written beside the old file first, so pulling the plug can not leave half a file."""
        if not self.changed or not self.path:
            return
        self.changed = False
        try:
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps(self.ships, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(new, self.path)
        except OSError as err:
            print(f"[panel] could not remember your ships: {err}", flush=True)
