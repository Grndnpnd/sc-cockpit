"""Which sounds the panel plays and which warning it shows, and when.

Everything is worked out from the values already made for the panel (`digest` in serial_panel.py). The panel leaves out
the sounds you switched off on its settings screen. Their names are the files in assets/sounds, and the blips in
tools/make_sounds.py. A warning's sound and its banner are decided together here, so they never disagree.
"""

from __future__ import annotations

import time

GREEN, AMBER, RED = 1, 2, 3
MODES = {"GUNS": "guns_mode", "MISSILE": "missile_mode", "SCAN": "scan_mode", "MINING": "mining_mode", "SALVAGE": "salvage_mode"}
SETTLE = 4.0  # after you sit down or change ship everything changes at once: that is not news
LINGER = 1.0  # the missile light goes out for a moment between two states: that is still the same lock or missile
NEWS = 7.0  # how long a line about a border, or a system that went off, stays up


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
        self.oxygen, self.no_air_at = Low(0.25, 0.35), None
        self.banner: list | None = None  # [headline, more, level] in the top bar of every page; the red ones large on Combat
        self.note: list | None = None  # only on Combat
        self.news: tuple = (-1e9, None)
        self.borders: dict = {}  # armistice and law: [the one that counts, a new one, since when]
        self.border_said = -1e9

    def reset(self, ship, now: float) -> None:
        self.ship, self.since, self.old = ship, now, {}
        self.shields, self.shields_out = Low(0.3, 0.5), Low(0.02, 0.15)
        self.hull, self.critical = Low(0.6, 0.65), Low(0.3, 0.35)
        self.fuel, self.quantum_fuel = Low(0.2, 0.3), Low(0.15, 0.25)
        self.mode_at = now
        self.missile_at = self.lock_at = -1e9  # when the light last showed one
        self.lock_from: float | None = None
        self.lock_said = False
        self.shields_gone = self.boost_low = self.boost_said = False
        self.engines_out: float | None = None
        self.off: tuple = ()
        self.off_at = now

    def border(self, key: str, value, now: float) -> tuple:
        """(before, now) once a new value has lasted a second: the game flickers at a border. None is no news."""
        if value is None:
            self.borders.pop(key, None)
            return ()
        known = self.borders.setdefault(key, [value, value, now])
        if value != known[1]:
            known[1:] = value, now
        if value == known[0] or now - known[2] < 1:
            return ()
        before, known[0] = known[0], value
        return before, value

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
                # Off while you are up in the air or in space is a failure, not parking. (A rover never counts as landed.)
                up = not d.get("ld") and (d.get("ar") == 2 or d.get("rh", 1e9) > 5)
                self.engines_out = now if up and not c[1] and not quiet else None
                say += ["engines_on"] if c[1] else ["alarm", "engines_off"] if up else ["engines_off"]
            if d.get("ld") or engines:
                self.engines_out = None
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
            if (c := self.changed("nav_spooled", int(d.get("mm") == "NAV" and bool(d.get("sd"))))) and c[1]:
                say.append("spooled")
            out += [] if quiet else [s for s in say if s]

            if (c := self.changed("generators", d.get("so"))) and c[1]:  # just switched on: they charge from nothing
                self.shields.said = self.shields_out.said = True
            # Shields also fall when they are switched off or the ship goes to NAV: only a steady ship in SCM counts.
            steady = d.get("mm") == "SCM" and now - self.mode_at > 5 and d.get("so")
            if steady and d.get("sf"):
                if self.shields_out.crossed(d.get("sv"), quiet):
                    self.shields.said = self.shields_gone = True
                    out += ["alarm", "shields_down"]
                elif self.shields.crossed(d.get("sv"), quiet):
                    out.append("shields_low")
            if not steady or (d.get("sv") or 0) > 0.15:
                self.shields_gone = False
            boost = d.get("br") or 0
            self.boost_low = d.get("mm") == "SCM" and bool(d.get("bc") or self.boost_low and boost < 0.3)
            if boost > 0.35:
                self.boost_said = False
            if self.boost_low and not self.boost_said:
                self.boost_said = True
                out += [] if quiet else ["boost_low"]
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
            # One line for each missile and each lock, however long it lasts or however soon it comes after the last one.
            light = (d.get("an") or [0] * 10)[9]
            if light > 4:
                if now - self.missile_at > LINGER:
                    out += ["missile", "missile_warning"]
                self.missile_at, self.lock_from, self.lock_said = now, None, False
            elif light >= AMBER:
                self.lock_from = self.lock_from or now
                self.lock_at = now
                if not self.lock_said and now - self.lock_from >= 0.4:  # the light often stays on a moment after a missile
                    self.lock_said = True
                    out.append("missile_lock")
            elif now - self.lock_at > LINGER:
                self.lock_from, self.lock_said = None, False
            off = tuple(d.get("of") or ())
            if off != self.off:
                self.off, self.off_at = off, now
            elif off and self.off_at and now - self.off_at > 3:  # for longer than a restart takes
                self.off_at = 0
                self.news = (now, [f"{off[0].upper()} OFF", "Its power is off", AMBER])

        self.at_borders(d, bool(ship), now, out)
        self.show(d if ship else {}, now)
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

    def at_borders(self, d: dict, ship: bool, now: float, out: list) -> None:
        """Armistice zones, and whose law applies. Not in a jump, where they fly past."""
        if d.get("qs") == "traveling":
            return
        zone = self.border("zone", d.get("zo") if d.get("a") else None, now)
        law = self.border("law", d.get("lw") or None if d.get("a") else None, now)
        line = ""
        if law:
            free = law[1].lower().startswith("ungoverned")
            line = "law_none" if free else "law_new"
            self.news = (now, ["UNGOVERNED SPACE", "No law here", AMBER] if free else [law[1].upper(), "Their law applies here", GREEN])
        if zone:
            line = "zone_in" if zone[1] else "zone_out"
            self.news = (now, ["ARMISTICE ZONE", "Weapons do not work here", GREEN] if zone[1] else ["LEFT THE ARMISTICE ZONE", "Weapons work again", AMBER])
        busy = now - max(self.missile_at, self.lock_at) < 5
        if line and ship and not busy and now - self.border_said > 10:
            self.border_said = now
            out.append(line)

    def show(self, d: dict, now: float) -> None:
        """The one thing to look at now, worst first."""
        self.banner = self.note = None
        if now - self.missile_at < LINGER:
            self.banner = ["MISSILE", f"Decoys {d.get('cd', '-')}     Noise {d.get('cn', '-')}", RED + 4]
        elif self.engines_out is not None and (d.get("ar") != 2 or now - self.engines_out < 10):  # in space you may drift on purpose
            self.banner = ["ENGINES OUT", "Tap Engines once to restart", RED + 4]
        elif now - self.lock_at < LINGER:
            self.banner = ["MISSILE LOCK", "Someone is aiming at you", RED]
        elif self.shields_gone:
            self.banner = ["SHIELDS DOWN", f"Hull {100 * (d.get('hu') or 0):.0f}%", RED]
        elif now - self.news[0] < NEWS:
            self.banner = self.news[1]
        if self.boost_low:
            self.note = ["BOOST LOW", f"{100 * (d.get('br') or 0):.0f}% left", AMBER]
