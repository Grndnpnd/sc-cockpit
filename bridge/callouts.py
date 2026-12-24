"""Which sounds the panel plays, and when: lines like "Landing gear down", and warnings.

Everything is worked out from the values already made for the panel (`digest` in serial_panel.py). The panel leaves out
what you switched off on its settings screen. The names are the files in assets/sounds.
"""

from __future__ import annotations

import time

GREEN, AMBER, RED = 1, 2, 3
MODES = {"GUNS": "guns_mode", "MISSILE": "missile_mode", "SCAN": "scan_mode", "MINING": "mining_mode", "SALVAGE": "salvage_mode"}
SETTLE = 4.0  # after you sit down or change ship everything changes at once: that is not news


class Low:
    """Says something once when a value drops under a line, and again only after it has recovered."""

    def __init__(self, line: float, back: float):
        self.line, self.back, self.said = line, back, False

    def crossed(self, value, quiet: bool) -> bool:
        if value is None:
            return False
        if value > self.back:
            self.said = False
        if value >= self.line or self.said:
            return False
        self.said = True
        return not quiet


class Callouts:
    def __init__(self):
        self.reset(None, 0.0)
        self.done = None
        self.foot = False
        self.missile_at = self.locked_at = -1e9
        self.locked = False
        self.oxygen, self.no_air_at = Low(0.25, 0.35), None

    def reset(self, ship, now: float) -> None:
        self.ship, self.since, self.old = ship, now, {}
        self.shields, self.shields_out = Low(0.3, 0.5), Low(0.02, 0.15)
        self.hull, self.critical = Low(0.6, 0.65), Low(0.3, 0.35)
        self.fuel, self.quantum_fuel = Low(0.2, 0.3), Low(0.15, 0.25)
        self.mode_at = now

    def changed(self, key: str, value) -> tuple:
        """(before, now) if it changed, else ()."""
        before, self.old[key] = self.old.get(key), value
        return (before, value) if before is not None and before != value else ()

    def update(self, d: dict, now: float | None = None) -> list[str]:
        now = time.monotonic() if now is None else now
        out: list[str] = []
        ship = d.get("sh") if d.get("v") else None
        if ship != self.ship:
            if ship and self.foot:
                out.append("welcome")
            self.reset(ship, now)
        self.foot = bool(d.get("a")) and not ship
        quiet = now - self.since < SETTLE

        if ship:
            _, _, _, doors, gear = d.get("sx") or [0] * 5
            engines = (d.get("sx") or [0])[0]
            say = []
            if gear != AMBER and (c := self.changed("gear", gear)):
                say.append("gear_down" if c[1] == GREEN else "gear_up")
            vtol = d.get("vt", 0)
            if vtol != AMBER and (c := self.changed("vtol", vtol)):
                say.append("vtol_on" if c[1] == GREEN else "vtol_off")
            if c := self.changed("doors", doors):
                say.append("doors_open" if c[1] else "doors_closed")
            if c := self.changed("engines", engines):
                say.append("engines_on" if c[1] else "engines_off")
            if c := self.changed("master", d.get("mm")):
                self.mode_at = now
                say.append({"NAV": "nav_mode", "SCM": "scm_mode"}.get(c[1], ""))
            if (c := self.changed("mode", d.get("om"))) and not any(x.endswith("_mode") for x in say):
                say.append(MODES.get(c[1], ""))
            if c := self.changed("quantum", d.get("qs")):
                if c[0] == "traveling":
                    say += ["jump", "quantum_done"]
            if c := self.changed("spooled", (d.get("sl") or 0) >= 0.999 and (d.get("cl") or 0) >= 0.999):
                say.append("quantum_ready" if c[1] and d.get("qs") != "traveling" else "")
            out += [] if quiet else [s for s in say if s]

            if (c := self.changed("generators", d.get("so"))) and c[1]:  # just switched on: they charge from nothing
                self.shields.said = self.shields_out.said = True
            # Shields also fall when they are switched off or the ship goes to NAV: only a steady ship in SCM counts.
            steady = d.get("mm") == "SCM" and now - self.mode_at > 5 and d.get("so")
            if steady and d.get("sf"):
                if self.shields_out.crossed(d.get("sv"), quiet):
                    self.shields.said = True
                    out += ["alarm", "shields_down"]
                elif self.shields.crossed(d.get("sv"), quiet):
                    out.append("shields_low")
            if self.critical.crossed(d.get("hu"), quiet):
                self.hull.said = True
                out += ["alarm", "hull_critical"]
            elif self.hull.crossed(d.get("hu"), quiet):
                out.append("hull_damaged")
            if self.fuel.crossed(d.get("h2") if engines else None, quiet):  # reads empty while the engines are off
                out.append("fuel_low")
            if self.quantum_fuel.crossed(d.get("qf"), quiet):
                out.append("quantum_fuel_low")
            # Seen live 12-23: the light is steady red while somebody has a lock on you, and flashes while a missile flies.
            light = (d.get("an") or [0] * 10)[9]
            if light > 4 and now - self.missile_at > 6:
                self.missile_at = now
                out += ["missile", "missile_warning"]
            elif AMBER <= light < 4 and not self.locked and now - max(self.locked_at, self.missile_at) > 6:
                self.locked_at = now
                out.append("missile_lock")
            self.locked = light >= AMBER

        if d.get("a"):
            if self.oxygen.crossed((d.get("o2") or [None])[0], (d.get("o2") or [0, "-"])[1] == "-"):
                out += ["alarm", "oxygen_low"]
            if d.get("he") == RED:  # helmet off where there is no air; said again while it stays that way
                self.no_air_at = self.no_air_at or now + 1
                if now >= self.no_air_at:
                    self.no_air_at = now + 20
                    out += ["alarm", "no_air"]
            else:
                self.no_air_at = None
        done = (d.get("ct"), *(d.get("cp") or (0, 0)))
        if self.done and done[0] and done[0] == self.done[0] and done[2] and done[1] >= done[2] > self.done[1]:
            out.append("contract_done")
        self.done = done
        return out
