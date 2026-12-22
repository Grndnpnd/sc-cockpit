"""Keeps a record of everything the live game has ever sent, and ticks off checklist.json from it.

Each step's "needs" is a list of tests on that record ("extra" is the same, but nice to have):
    path          the game sent this field             path=VALUE   it had this value (enum endings are enough)
    path~         it changed                           path>5       it went above 5 (or path<5)
    path#4        the list had at least 4 entries      event:NAME   this event arrived
    press:NAME    this action was sent and the game said OK

Saved in captures/live-check/: seen.json (the record, kept between runs) and timeline-*.jsonl (every
change that is not just a number moving, for working out what a button really did).
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from pathlib import Path

from google.protobuf.unknown_fields import UnknownFieldSet

import sc_telemetry_pb2 as pb

CHECKLIST = Path(__file__).resolve().parent / "checklist.json"
TEST = re.compile(r"^([\w.]+?)(?:(~)$|([=<>#])(.+))?$")


def word(value) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def flatten(data, path: str, out: dict) -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            flatten(value, f"{path}.{key}" if path else key, out)
    elif isinstance(data, list):
        out[path + "#"] = [len(data)]
        for item in data:
            kind = str(item.get("type", "")).rsplit("_", 1)[-1] if isinstance(item, dict) else ""
            flatten(item, f"{path}.{kind}" if kind else path, out)  # decoys and noise are counted apart
    else:
        out.setdefault(path, []).append(data)


def every_field(message=pb.TelemetryStreamResponse.DESCRIPTOR, path: str = "") -> list[str]:
    """Every value the schema allows, written as checklist tests."""
    out = []
    for field in message.fields:
        name = f"{path}.{field.name}" if path else field.name
        if name == "events":
            out += ["event:" + v.name.removeprefix("GAME_EVENT_TYPE_")
                    for v in pb.GameEvent.GameEventType.DESCRIPTOR.values if v.number]
        elif name == "weapons.countermeasures":
            out += ["weapons.countermeasures.DECOY.amount", "weapons.countermeasures.NOISE.amount"]
        elif field.message_type:
            out += every_field(field.message_type, name)
        elif field.enum_type:
            out += [f"{name}={v.name}" for v in field.enum_type.values if v.number]
        elif field.type == field.TYPE_BOOL:
            out += [f"{name}=true", f"{name}=false"]
        else:
            out.append(name)
    return out


class LiveCheck:
    def __init__(self, folder: Path, notes: deque):
        self.folder, self.notes = folder, notes
        folder.mkdir(parents=True, exist_ok=True)
        self.file = folder / "seen.json"
        try:
            old = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        self.values: dict[str, dict] = old.get("values", {})
        self.events: dict[str, int] = old.get("events", {})
        self.presses: dict[str, dict] = old.get("presses", {})
        self.unknown: list[str] = old.get("unknown", [])
        self.steps = json.loads(CHECKLIST.read_text(encoding="utf-8"))
        self.timeline = folder / time.strftime("timeline-%Y%m%d-%H%M%S.jsonl")
        self.now: dict[str, str] = {}
        self.recent: deque = deque(maxlen=1)  # (time, action) of the last press, watched for what it changes
        self.dirty, self.checked = False, 0.0
        self.done = {s["id"] for s in self.steps if self.is_done(s)}

    # -- recording --------------------------------------------------------
    def log(self, entry: dict) -> None:
        with self.timeline.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": round(time.time(), 2), **entry}) + "\n")

    def frame(self, state: dict, raw: pb.TelemetryStreamResponse) -> None:
        now, flat = time.time(), {}
        flatten({k: v for k, v in state.items() if v}, "", flat)
        changes = {}
        for path, items in flat.items():
            seen = self.values.setdefault(path, {})
            for v in items:
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    if v < seen.get("min", v + 1) or v > seen.get("max", v - 1):
                        seen["min"], seen["max"] = min(v, seen.get("min", v)), max(v, seen.get("max", v))
                        self.dirty = True
                elif word(v) not in seen.setdefault("words", []) and len(seen["words"]) < 60:
                    seen["words"].append(word(v))
                    self.dirty = True
            if "words" in seen:
                text = " | ".join(map(word, items))
                if self.now.get(path) != text:
                    if path in self.now:
                        changes[path] = text
                    self.now[path] = text
        for path in [p for p in self.now if p not in flat]:  # a section went away, such as leaving the ship
            del self.now[path]
            changes[path] = None
        if changes:
            self.log(changes)
            if self.recent and now - self.recent[-1][0] < 2:
                effect = self.presses[self.recent[-1][1]].setdefault("changed", [])
                effect += [f"{p}={v}" for p, v in changes.items() if f"{p}={v}" not in effect][:12 - len(effect)]
        for event in raw.events.events:
            name = pb.GameEvent.GameEventType.Name(event.type).removeprefix("GAME_EVENT_TYPE_")
            self.events[name] = self.events.get(name, 0) + 1
            self.dirty = True
            self.log({"event": name})
        if now - self.checked > 1:
            self.checked = now
            self.find_unknown(raw, "")
            self.tick()

    def find_unknown(self, message, path: str) -> None:
        """Fields the game sends that our copy of the schema does not have: a patch added something."""
        for field in UnknownFieldSet(message):
            name = f"{path or 'frame'} field {field.field_number}"
            if name not in self.unknown:
                self.unknown.append(name)
                self.dirty = True
                print(f"[check] the game sent something new: {name}", flush=True)
        for field, value in message.ListFields():
            if field.message_type:
                for item in value if hasattr(value, "add") else [value]:
                    self.find_unknown(item, f"{path}.{field.name}" if path else field.name)

    def press(self, action: str, result: dict) -> None:
        entry = self.presses.setdefault(action, {"results": {}})
        entry["results"][result["status"]] = entry["results"].get(result["status"], 0) + 1
        if result.get("message"):
            entry["message"] = result["message"]
        self.recent.append((time.time(), action))
        self.dirty = True
        self.log({"press": action, "result": result["status"]})

    # -- checking ---------------------------------------------------------
    def passed(self, test: str) -> bool:
        kind, _, name = test.partition(":")
        if kind == "event":
            return name in self.events
        if kind == "press":
            return "OK" in self.presses.get(name, {}).get("results", {})
        path, changed, op, want = TEST.match(test).groups()
        if op == "#":
            return self.values.get(path + "#", {}).get("max", 0) >= int(want)
        seen = self.values.get(path)
        if seen is None:
            return False
        low, high, words = seen.get("min", 0), seen.get("max", 0), seen.get("words", [])
        if changed:
            return len(words) > 1 or high - low > 0.02
        if op == "=":
            return any(w == want or w.endswith("_" + want) for w in words)
        return high > float(want) if op == ">" else low < float(want) if op == "<" else True

    def is_done(self, step: dict) -> bool:
        return bool(step.get("needs")) and all(map(self.passed, step["needs"]))

    def tick(self) -> None:
        for step in self.steps:
            if step["id"] not in self.done and self.is_done(step):
                self.done.add(step["id"])
                self.notes.append(f"Check {step['id']} done")
                print(f"[check] {step['id']} done: {step['do']}", flush=True)
        if self.dirty:
            self.dirty = False
            part = self.file.with_suffix(".tmp")
            part.write_text(json.dumps({"values": self.values, "events": self.events, "presses": self.presses,
                                        "unknown": self.unknown}, indent=1), encoding="utf-8")
            part.replace(self.file)

    def report(self) -> dict:
        def left(step, key):
            return [t for t in step.get(key, []) if not self.passed(t)]
        return {"steps": [{**{k: s.get(k, "") for k in ("id", "part", "do", "see", "tell")},
                           "done": s["id"] in self.done, "auto": bool(s.get("needs")),
                           "left": left(s, "needs"), "extra": left(s, "extra")} for s in self.steps],
                "never": [t for t in every_field() if not self.passed(t)], "all": len(every_field()),
                "refused": {a: p["results"] for a, p in self.presses.items() if "OK" not in p["results"]},
                "effects": {a: p["changed"] for a, p in self.presses.items() if p.get("changed")},
                "pressed": len(self.presses), "unknown": self.unknown}
