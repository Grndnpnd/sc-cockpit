"""Check which tabs the panel gets for each seat and mode, and when it changes tab by itself. Never talks to the game.

    python tools/tabs_test.py                                # made-up flights
    python tools/tabs_test.py captures/live-check/*.jsonl    # also replay recordings and print every change
"""
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bridge"))
from tabs import Tabs  # noqa: E402

failed = 0
SEATED, FOOT = "ACTOR_LOCOMOTION_STATE_SEATED", "ACTOR_LOCOMOTION_STATE_ON_FOOT"


def state(seat="pilot", mode="COMBAT", ready=True, ship=True, turret=False, guns=4, hit="NOMINAL", hull=1.0, shield=1.0, master="SCM"):
    if seat == "menu":
        return {"actor": None}
    if seat == "foot":
        return {"actor": {"state": {"locomotion": FOOT, "seat_name": "", "crew_role": "ACTOR_CREW_ROLE_UNSPECIFIED"}}}
    role = {"pilot": "PILOT", "gunner": "CREW", "crew": "CREW"}[seat] if ship else "UNSPECIFIED"
    st = {"actor": {"state": {"locomotion": SEATED, "seat_name": f"X_{seat}_Seat", "crew_role": f"ACTOR_CREW_ROLE_{role}",
                              "operator_mode": f"ACTOR_OPERATOR_MODE_{mode}"}}}
    if ship:
        st["vehicle"] = {"state": {"health": hull, "shields": {"level": shield}, "power": {"shield_generators": True},
                                   "master_mode": {"mode": f"VEHICLE_MASTER_MODE_{master}"},
                                   "annunciators": {"hit": f"ANNUNCIATOR_STATE_{hit}"}}}
        st["weapons"] = {"weapons": [{"ready_to_fire": ready}] * (0 if seat == "crew" else guns)}
        st["turret"] = {"light_amplification": False} if turret else None
    return st


class Run:
    def __init__(self, role="auto"):
        self.tabs, self.now, self.went = Tabs(), 100.0, 0
        self.tabs.role = role

    def step(self, name, want=None, jump=None, wait=2.0, **kw):
        global failed
        self.now += wait
        view = self.tabs.update(state(**kw), self.now)
        got = " ".join(t[1] for t in view["tabs"])
        went = view["go"][0] != self.went
        self.went = view["go"][0]
        to = {0: "FLIGHT", 1: "SHIP", 2: "PILOT", 4: "FIGHT", 5: "JOB"}[view["go"][1]] + ("" if view["go"][2] else "?") if went else ""
        ok = (want is None or got == want) and (jump is None or to == jump) and len(view["tabs"]) <= 5
        failed += not ok
        print("PASS " if ok else "FAIL ", name, "" if ok else f"  got [{got}] jump [{to}], want [{want}] jump [{jump}]")


r = Run()
PLAIN, FIGHT = "FLIGHT SHIP PILOT ALL", "FLIGHT COMBAT SHIP PILOT ALL"
r.step("main menu", PLAIN, "", seat="menu")
r.step("spawned on foot", "PILOT ALL", seat="foot")
r.step("sitting down, no ship yet: nothing changes", "PILOT ALL", "", ship=False)
r.step("pilot in NAV", PLAIN, "FLIGHT", mode="QUANTUM_NAVIGATION", master="NAVIGATION")
r.step("SCM brings guns: Combat appears, stays on Flight", FIGHT, "")
r.step("first shot: guns not ready", FIGHT, "", ready=False, wait=3)
r.step("ready again: Combat, if you did not pick a tab", FIGHT, "FIGHT?", wait=0.2)
r.step("missiles", FIGHT, "FIGHT", mode="MISSILE", ready=False)
r.step("scan: its own tab", "FLIGHT SCAN SHIP PILOT ALL", "JOB", mode="SCANNING", ready=False)
r.step("back to guns: not a shot", FIGHT, "", mode="COMBAT", wait=0.2)
r.step("shields go down a little: hit", FIGHT, "FIGHT?", shield=0.9, wait=6)
r.step("shields recover", FIGHT, "", shield=1.0)
r.step("switching to NAV drops the shields: Combat stays 30 s after a hit", FIGHT, "", mode="FLIGHT", master="NAVIGATION", shield=0.0)
r.step("half a minute later it is gone", PLAIN, "", mode="FLIGHT", master="NAVIGATION", shield=0.0, wait=31)
r.step("hull damage in NAV", FIGHT, "FIGHT?", mode="FLIGHT", master="NAVIGATION", shield=0.0, hull=0.95)
r.step("later, mining", "FLIGHT MINING SHIP PILOT ALL", "JOB", mode="MINING", hull=0.95, wait=40)
r.step("getting up: ship gone, still in the seat", None, "", ship=False)
r.step("on foot", "PILOT ALL", "PILOT", seat="foot")
r.step("turret seat", "TURRET SHIP PILOT ALL", "FIGHT", seat="gunner", turret=True, mode="QUANTUM_NAVIGATION")
r.step("the turret part goes away while you use it", "TURRET SHIP PILOT ALL", "", seat="gunner", mode="QUANTUM_NAVIGATION")
r.step("passenger seat", "SHIP PILOT ALL", "SHIP", seat="crew", mode="FLIGHT")
r.step("stuck without a ship for 11 s: on foot", None, None, seat="crew", ship=False)
r.step("   and then", "PILOT ALL", "PILOT", seat="crew", ship=False, wait=11)
r = Run()
r.step("unarmed ship in SCM: no Combat", PLAIN, "FLIGHT", guns=0)
r = Run("gunner")
r.step("role set to gunner in the pilot seat", "TURRET SHIP PILOT ALL", "FIGHT")
r = Run("everything")
r.step("role set to everything, in NAV", FIGHT, None, mode="FLIGHT")
t = Tabs()
v = t.update(state(seat="foot"), 1)
for name, ok in (("on foot: emotes yes, ship power no", t.allowed(v, "player_emotes", []) and not t.allowed(v, "spaceship_power", [])),
                 ("pilot: power yes, mining only in a mining ship",
                  (p := t.update(state(), 2)) and t.allowed(p, "spaceship_power", []) and not t.allowed(p, "spaceship_mining", [])
                  and t.allowed(p, "spaceship_mining", ["mining"]) and not t.allowed(p, "player_emotes", []))):
    failed += not ok
    print("PASS " if ok else "FAIL ", "All tab,", name)

# Recordings hold only what changed, so build the full picture up again.
for path in [p for a in sys.argv[1:] for p in sorted(glob.glob(a))]:
    flat, tabs, last = {}, Tabs(), None
    print("---", Path(path).name)
    for line in open(path, encoding="utf-8"):
        row = json.loads(line)
        now = row.pop("t")
        if "press" in row or "event" in row:
            continue
        flat.update(row)
        st: dict = {}
        for key, value in flat.items():
            if value is None or not key.startswith(("actor.state.", "vehicle.state.", "turret.")):
                continue
            *path_, leaf = key.split(".")
            at = st
            for part in path_:
                at = at.setdefault(part, {})
            if isinstance(at, dict):
                at[leaf] = value
        ready = flat.get("weapons.weapons.ready_to_fire")
        if ready:
            st["weapons"] = {"weapons": [{"ready_to_fire": x == "true"} for x in ready.split(" | ")]}
        view = tabs.update(st, now)
        shown = (view["place"], " ".join(t[1] for t in view["tabs"]), view["go"][0])
        if shown != last:
            import time
            print(time.strftime("%H:%M:%S", time.localtime(now)), *shown[:2], f"-> page {view['go'][1]}{'' if view['go'][2] else '?'}" if last and shown[2] != last[2] else "")
            last = shown
sys.exit(bool(failed))
