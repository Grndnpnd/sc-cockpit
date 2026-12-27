"""Places you saved, in bridge/spots.json on this PC. The telemetry only sends place names. The game's own chat command
/showlocation copies the exact place, in metres from the middle of the star system, and that is read from the clipboard.
"""

from __future__ import annotations

import ctypes
import json
import math
import re
import sys
import time
from ctypes import wintypes
from pathlib import Path

FILE = Path(__file__).resolve().parent / "spots.json"
MOST = 50  # spots kept
NAME = 24  # letters in a name
NUMBER = r"\s*(-?\d{1,15}(?:\.\d{1,9})?(?:e[+-]?\d{1,2})?)"
COPIED = re.compile(rf"\s*Coordinates:\s*x:{NUMBER}\s+y:{NUMBER}\s+z:{NUMBER}\s*", re.I)
BODY = re.compile(r"[A-Za-z]+\d+[a-z]?")  # Stanton2 is Crusader, Stanton2c its moon Yela


def parse(text: str) -> list[float] | None:
    """x, y and z in metres, or None if it is anything else."""
    match = COPIED.fullmatch(text)
    return [float(n) for n in match.groups()] if match else None


class Clipboard:
    """What the game copied. Text copied while another program is in front is never read, and nothing but the one line
    /showlocation gives is ever used."""

    def __init__(self):
        self.on = sys.platform == "win32"
        if not self.on:
            return
        self.user, self.kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.OpenClipboard.argtypes = [wintypes.HWND]
        self.user.GetClipboardData.argtypes, self.user.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.OpenProcess.argtypes, self.kernel.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.GlobalLock.argtypes, self.kernel.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
        self.kernel.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        self.kernel.GlobalSize.argtypes, self.kernel.GlobalSize.restype = [wintypes.HGLOBAL], ctypes.c_size_t
        self.count = self.user.GetClipboardSequenceNumber()  # what was there before does not count

    def in_front(self) -> bool:
        """The game is the window you are in."""
        window, kind, title = self.user.GetForegroundWindow(), ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        if not window:
            return False
        self.user.GetClassNameW(window, kind, 64)
        self.user.GetWindowTextW(window, title, 64)
        return kind.value == "CryENGINE" and title.value.strip().startswith("Star Citizen") or self.program(window) == "starcitizen.exe"

    def program(self, window) -> str:
        number, path, size = wintypes.DWORD(), ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        self.user.GetWindowThreadProcessId(window, ctypes.byref(number))
        process = self.kernel.OpenProcess(0x1000, False, number)  # only to ask for its name
        if not process:
            return ""
        try:
            return Path(path.value).name.lower() if self.kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)) else ""
        finally:
            self.kernel.CloseHandle(process)

    def look(self) -> str:
        """The new text, once. Call it a few times a second."""
        if not self.on or (count := self.user.GetClipboardSequenceNumber()) == self.count:
            return ""
        if not self.in_front():
            self.count = count
            return ""
        if not self.user.OpenClipboard(None):
            return ""  # the game still has it open: look again next time
        try:
            self.count = count
            data = self.user.GetClipboardData(13)  # Unicode text
            size = self.kernel.GlobalSize(data) if data else 0
            if not 0 < size <= 1024 or not (at := self.kernel.GlobalLock(data)):
                return ""
            try:
                return ctypes.string_at(at, size - size % 2).decode("utf-16-le", "replace").split("\0")[0]
            finally:
                self.kernel.GlobalUnlock(data)
        finally:
            self.user.CloseClipboard()


def metres(n: float) -> str:
    for size, unit in ((1e9, "Gm"), (1e6, "Mm"), (1e3, "km")):
        if n >= size * 0.9995:
            n /= size
            return f"{n:.0f} {unit}" if n >= 100 else f"{n:.1f} {unit}"
    return f"{n:.0f} m"


class Spots:
    """Your spots, newest first. Without a file nothing is kept (the demo)."""

    def __init__(self, file: Path | None = None):
        self.file, self.version, self.list = file, 1, []
        self.here: dict | None = None  # where you were when you last typed the command
        self.told = self.saved = 0  # count the times you typed it, and the spots you saved
        self.damaged = False
        try:
            read = json.loads(file.read_text(encoding="utf-8")) if file and file.exists() else []
            self.list = [s for s in read if self.good(s)][:MOST]
            self.damaged = len(self.list) != len(read)
        except (OSError, ValueError, TypeError) as err:
            self.damaged = True
            print(f"[spots] could not read {file.name}: {err}", flush=True)

    @staticmethod
    def good(s) -> bool:
        return (isinstance(s, dict) and isinstance(s.get("id"), int) and isinstance(s.get("name"), str) and isinstance(s.get("at"), (int, float))
                and isinstance(s.get("places"), list) and all(isinstance(p, list) and len(p) == 2 and all(isinstance(t, str) for t in p) for p in s["places"])
                and isinstance(s.get("xyz"), list) and len(s["xyz"]) == 3 and all(isinstance(n, (int, float)) for n in s["xyz"]))

    def copied(self, text: str, location: dict | None, clock: int | None = None) -> bool:
        """`location` is the telemetry's, as the command does not say which star system it means."""
        if not (xyz := parse(text)):
            return False
        places = [[str(p.get("id") or ""), str(p.get("display_name") or "")] for p in (location or {}).get("hierarchy") or []]
        self.here = {"xyz": xyz, "places": places, "at": time.time(), "clock": int(clock or 0)}  # the game's clock: planets turn by it
        self.told += 1
        self.version += 1
        return True

    def save(self, name: str) -> dict | None:
        """The place you are at. The same name again becomes "Cave 2"."""
        name = self.tidy(name)
        if not self.here or not name or len(self.list) >= MOST:
            return None
        taken, base, n = {s["name"].lower() for s in self.list}, name, 1
        while name.lower() in taken:
            n += 1
            name = f"{base[:NAME - len(str(n)) - 1].rstrip()} {n}"
        spot = {"id": max((s["id"] for s in self.list), default=0) + 1, "name": name, **self.here}
        self.list.insert(0, spot)
        self.saved += 1
        self.keep()
        return spot

    def rename(self, number: int, name: str) -> bool:
        spot, name = self.find(number), self.tidy(name)
        if not spot or not name:
            return False
        spot["name"] = name
        self.keep()
        return True

    def remove(self, number: int) -> bool:
        spot = self.find(number)
        if spot:
            self.list.remove(spot)
            self.keep()
        return bool(spot)

    def find(self, number: int) -> dict | None:
        return next((s for s in self.list if s["id"] == number), None)

    @staticmethod
    def tidy(name: str) -> str:
        return " ".join(re.sub(r"[^\w \-.']", " ", name).split())[:NAME].strip()

    def keep(self) -> None:
        """Written beside the old file first, so pulling the plug can not leave half a file."""
        self.version += 1
        if not self.file:
            return
        try:
            if self.damaged:  # keep what could not be read
                self.damaged = False
                self.file.replace(self.file.with_suffix(".bad"))
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps(self.list, indent=1, ensure_ascii=False), encoding="utf-8")
            new.replace(self.file)
        except OSError as err:
            print(f"[spots] could not save: {err}", flush=True)

    # -- how it reads on the panel -----------------------------------------------------------------------
    @staticmethod
    def place(spot: dict) -> str:
        """The two smallest places it is in: "Yela, Crusader"."""
        names = [name for _, name in spot["places"][1:] or spot["places"] if name]
        return ", ".join(names[:-3:-1]) or "Place unknown"

    @staticmethod
    def body(spot: dict) -> str:
        """The planet or moon it turns with, if it does. Stations (RR_...) stay where they are."""
        places = spot["places"]
        if places and places[-1][0].startswith("RR_"):
            return ""
        return next((name for key, name in reversed(places) if BODY.fullmatch(key)), "")

    def away(self, spot: dict) -> str:
        """How far from where you last typed the command, or what stands in the way of saying so."""
        if not spot["places"]:
            return ""
        if body := self.body(spot):  # it has turned since, so a distance would be wrong
            return f"At {body}"
        if not self.here or not self.here["places"]:
            return ""
        if self.here["places"][0][0] != spot["places"][0][0]:
            return spot["places"][0][1]
        return metres(math.dist(self.here["xyz"], spot["xyz"]))
