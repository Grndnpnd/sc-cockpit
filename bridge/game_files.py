"""Finds the Star Citizen install, so nobody has to type the path."""

from __future__ import annotations

import os
import string
from functools import lru_cache
from pathlib import Path

PATTERNS = ("StarCitizen/LIVE", "*/StarCitizen/LIVE", "*/*/StarCitizen/LIVE")


@lru_cache(maxsize=1)
def live_folder() -> Path | None:
    """The game's LIVE folder: $SC_LIVE_DIR if set, else the first one found up to two folders deep on any drive."""
    if os.environ.get("SC_LIVE_DIR"):
        return Path(os.environ["SC_LIVE_DIR"])
    for letter in string.ascii_uppercase:
        drive = Path(f"{letter}:/")
        try:
            if not drive.exists():
                continue
            for pattern in PATTERNS:
                for folder in drive.glob(pattern):
                    if (folder / "Bin64" / "StarCitizen.exe").exists():
                        return folder
        except OSError:  # an empty card reader, or a folder we may not read
            continue
    return None


def exe() -> Path | None:
    return live_folder() and live_folder() / "Bin64" / "StarCitizen.exe"


def profile() -> str:
    """Where the game keeps the telemetry passphrase ('' if the game was not found)."""
    live = live_folder()
    return str(live / "user" / "client" / "0" / "Profiles" / "default" / "attributes.xml") if live else ""
