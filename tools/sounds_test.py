"""Check which sounds play and when, with made-up flights. Needs no panel and never talks to the game.

    python tools/sounds_test.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
from callouts import Callouts  # noqa: E402

failed = 0
CALM = {"v": 1, "a": 1, "sh": "Asgard", "sx": [1, 0, 1, 0, 0], "vt": 0, "mm": "SCM", "om": "GUNS", "qs": "idle", "sl": 0, "cl": 0, "so": 1,
        "sf": [1, 1], "sv": 1.0, "hu": 1.0, "h2": 0.9, "qf": 0.9, "an": [1] * 7 + [0] * 3, "o2": [1.0, "100"], "he": 1}


class Flight:
    def __init__(self, **start):
        self.c, self.now, self.d = Callouts(), 100.0, {**CALM, **start}
        self.go(10)

    def go(self, seconds=1.0, **change):
        self.d.update(change)
        out = []
        for _ in range(max(1, int(seconds * 10))):
            self.now += 0.1
            out += self.c.update(self.d, self.now)
        return out


def check(name, got, want):
    global failed
    failed += got != want
    print(("PASS  " if got == want else "FAIL  ") + name + ("" if got == want else f"   got {got}, wanted {want}"))


f = Flight()
check("a calm flight is silent", f.go(60), [])
check("gear: silent while moving, one line when down", f.go(2, sx=[1, 0, 1, 0, 2]) + f.go(2, sx=[1, 0, 1, 0, 1]), ["gear_down"])
check("gear up", f.go(2, sx=[1, 0, 1, 0, 2]) + f.go(2, sx=[1, 0, 1, 0, 0]), ["gear_up"])
check("VTOL", f.go(1, vt=2) + f.go(1, vt=1) + f.go(1, vt=2) + f.go(1, vt=0), ["vtol_on", "vtol_off"])
check("doors and engines", f.go(1, sx=[1, 0, 1, 1, 0]) + f.go(1, sx=[0, 0, 1, 0, 0]) + f.go(1, sx=[1, 0, 1, 0, 0]),
      ["doors_open", "doors_closed", "engines_off", "engines_on"])
check("NAV drops the shields: no warning", f.go(3, mm="NAV", om="QT") + f.go(3, sv=0.0) + f.go(3, mm="SCM", om="GUNS") + f.go(6, sv=1.0),
      ["nav_mode", "scm_mode"])
check("shields: low, then down, once each", f.go(3, sv=0.25) + f.go(3, sv=0.2) + f.go(3, sv=0.0) + f.go(3, sv=0.01), ["shields_low", "alarm", "shields_down"])
check("again after they came back", f.go(3, sv=1.0) + f.go(1, sv=0.1), ["shields_low"])
check("switched off by hand: no warning", Flight().go(1, so=0) + Flight(so=0).go(5, sv=0.0), [])
check("one big hit says only the worst", f.go(3, hu=0.2), ["alarm", "hull_critical"])
check("fuel and quantum fuel", f.go(5, h2=0.19, qf=0.1), ["fuel_low", "quantum_fuel_low"])
check("missile warning, not more than every 6 s", f.go(5, an=[1] * 9 + [7]) + f.go(3, an=[1] * 9 + [0]) + f.go(1, an=[1] * 9 + [7]), ["missile", "missile_warning"] * 2)
f = Flight()
check("a quantum jump", f.go(2, qs="aligning", sl=1.0, cl=1.0) + f.go(5, qs="traveling") + f.go(1, qs="cooldown", sl=0, cl=0), ["quantum_ready", "jump", "quantum_done"])
check("shields charging after they are switched on: no warning", Flight(so=0, sv=0.0).go(20, so=1), [])
check("engines off, tank reads empty: no warning", Flight().go(8, sx=[0, 0, 1, 0, 0], h2=0.0), ["engines_off"])
check("a lock first, then the missile", f.go(8, an=[1] * 9 + [0]) + f.go(2, an=[1] * 9 + [3]) + f.go(5, an=[1] * 9 + [7]), ["missile_lock", "missile", "missile_warning"])
f.go(1, an=[1] * 9 + [0])
check("modes", f.go(1, om="MISSILE") + f.go(1, om="SCAN") + f.go(1, om="MINING") + f.go(1, om="FLIGHT"), ["missile_mode", "scan_mode", "mining_mode"])
f = Flight(v=0, sh="On foot", he=2)
check("sitting down in a ship with its gear out: only the welcome", f.go(8, v=1, sh="Asgard", sx=[0, 0, 0, 1, 1], he=2), ["welcome"])
check("starting the bridge in a damaged ship is silent", Flight(hu=0.2, sv=0.0, h2=0.05).go(20), [])
f = Flight(v=0, sh="On foot")
check("helmet off without air: after a second, then every 20 s", f.go(0.9, he=3) + f.go(21, he=3), ["alarm", "no_air"] * 2)
check("oxygen", f.go(2, he=1, o2=[0.2, "20"]), ["alarm", "oxygen_low"])
f = Flight(ct="Deliver", cp=[1, 3])
check("contract", f.go(1, cp=[2, 3]) + f.go(1, cp=[3, 3]) + f.go(1, ct="Other", cp=[0, 1]), ["contract_done"])
check("back at the menu is silent", f.go(3, v=0, a=0, sh="At the menu", o2=[0, "-"], he=0), [])

used = set(re.findall(r'"([a-z_]+)"', (ROOT / "bridge" / "callouts.py").read_text()))
made = (ROOT / "panel" / "src" / "assets" / "sounds.bin").read_bytes()
names = {made[4 + 28 * i:20 + 28 * i].split(b"\0")[0].decode() for i in range(int.from_bytes(made[:4], "little"))}
wanted = {"gear_down", "gear_up", "shields_down", "welcome", "alarm", "missile", "jump", "contract_done", "no_air", "salvage_mode"}
check("every sound it can ask for is in the panel", sorted((used & {p.stem for p in (ROOT / "assets" / "sounds").iterdir()} | wanted) - names), [])
print("ALL PASS" if not failed else f"{failed} FAILED")
sys.exit(bool(failed))
