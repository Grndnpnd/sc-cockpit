"""Press every safe button once, then put the settings back, and list what the game said. The bridge must be running.

    python tools/sweep.py parked      # power, doors, lights, flight and weapon settings: landed, in the pilot seat
    python tools/sweep.py mining      # the mining buttons, in a mining ship
    python tools/sweep.py salvage     # the salvage buttons, in a salvage ship
    python tools/sweep.py parked 0.3  # seconds between presses (1.5 if left out), for testing without the game

Never sends eject, self destruct, emergency exit, jettison, quantum engage, docking, ATC, hail, transform or emotes,
nor the throttle settings: the game does not report those, so they could not be put back.
The bridge records what each press changed: see captures/live-check/seen.json.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bridge"))
from live_check import flatten, word  # noqa: E402

URL = "http://127.0.0.1:8765"
NEVER = ("eject", "self_destruct", "emergency_exit", "jettison", "qdrive", "docking", "atc", "hail", "turret", "emote",
         "transform", "throttle")
PARKED = ("lights_controller", "spaceship_power", "spaceship_movement", "spaceship_weapons", "seat_general",
          "spaceship_radar", "spaceship_scanning")


def call(path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(URL + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as reply:
        return json.load(reply)


def rank(name: str) -> int:
    """Off, then on, then switch there and back, so everything ends as it started or switched on."""
    return 0 if name.endswith(("_off", "_retract")) else 1 if name.endswith(("_on", "_deploy")) else 2


def settings() -> dict[str, str]:
    """Everything the sweep can change, as path -> value."""
    state = call("/api/state")["state"]
    ship = state["vehicle"]["state"]
    out: dict[str, list] = {}
    for path, data in (("weapons.settings", (state.get("weapons") or {}).get("settings")),
                       ("vehicle.state.flight.settings", ship["flight"]["settings"]), ("vehicle.state.power", ship.get("power")),
                       ("vehicle.state.doors", ship.get("doors")), ("vehicle.state.lights_enabled", ship.get("lights_enabled")),
                       ("vehicle.state.master_mode.mode", ship.get("master_mode", {}).get("mode")),
                       ("vehicle.state.flight.state.vtol", ship["flight"]["state"].get("vtol")),
                       ("actor.state.operator_mode", state["actor"]["state"].get("operator_mode"))):
        flatten(data, path, out)
    return {path: word(values[0]) for path, values in out.items()}


def put_back(before: dict[str, str]) -> list[str]:
    """Undo with the actions the recorder saw set each value. Returns what is still different."""
    for _ in range(2):
        effects, now = call("/api/check").get("effects", {}), settings()
        for path, value in before.items():
            if now.get(path) == value:
                continue
            fix = [a for a, changed in effects.items() if f"{path}={value}" in changed]
            fix.sort(key=lambda a: ("toggle" in a or "cycle" in a, len(effects[a])))
            if fix:
                print(f"putting back {path}: {fix[0]}", flush=True)
                call("/api/trigger", {"action": fix[0]})
                time.sleep(2.5)
                now = settings()
    now = settings()
    return [f"{p}: was {v}, now {now.get(p)}" for p, v in before.items() if now.get(p) != v]


def main() -> None:
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    pace = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5
    if kind not in ("parked", "mining", "salvage"):
        sys.exit(__doc__)
    flying = ((call("/api/state")["state"].get("vehicle") or {}).get("state")) or {}
    if not flying:
        sys.exit("You are not in a ship.")
    if kind == "parked" and not flying["flight"]["state"]["is_landed"]:
        sys.exit("Land first: this switches the power and the engines off and on.")
    wanted = PARKED if kind == "parked" else (f"spaceship_{kind}",)
    names = [a["action_name"] for a in call("/api/actions")["actions"]
             if a["category"] in wanted and not any(w in a["action_name"] for w in NEVER)]
    names = [n for n in names if "landing_system" not in n]  # the gear stays down while parked
    plan = []
    for name in sorted(names, key=lambda n: (n.rsplit("_", 1)[0], rank(n))):
        plan += [name, name] if "toggle" in name else [name]
    if kind != "parked":
        plan = [f"v_set_{kind}_mode"] + plan
    before = settings()
    results: dict[str, list[str]] = {}
    for i, name in enumerate(plan):
        status = call("/api/trigger", {"action": name})["status"]
        if name not in results.setdefault(status, []):
            results[status].append(name)
        print(f"{i + 1}/{len(plan)} {name}: {status}", flush=True)
        time.sleep(pace)
    print("\n" + "\n".join(f"{s}: {len(n)}" + ("" if s == "OK" else "  " + ", ".join(n)) for s, n in results.items()))
    print("Settings: " + ("; ".join(put_back(before)) or "all back as they were"))


if __name__ == "__main__":
    main()
