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
SIDES = ("FRONT", "RIGHT", "REAR", "LEFT")  # as the panel gets them, clockwise
FIGHT = 45.0  # this long after a hit, lock or missile you are still in a fight
OWN_CUT = 3.0  # engines that stop this soon after you switched them off on the panel are no failure
HIT = 8  # place of the game's HIT light in "an"


class Low:
    """Says something once when a value drops under a line, and again only after it has recovered. `hold` is how many
    seconds it must stay there: the tanks read empty for a moment while the engines stop."""

    def __init__(self, line: float, back: float, hold: float = 0.0):
        self.line, self.back, self.hold, self.said = line, back, hold, False
        self.since: float | None = None

    def crossed(self, value, quiet: bool, now: float = 0.0) -> bool:
        if value is None or value >= self.line:
            self.since = None
        if value is None:
            return False
        if value > self.back:
            self.said = False
        if value >= self.line or self.said:
            return False
        self.since = now if self.since is None else self.since
        if now - self.since < self.hold:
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
        self.news: tuple = (-1e9, None)  # (since when it is in view, the line)
        self.news_seen: tuple = (None, 0.0)  # (that line, when it was new)
        self.shown_at = 0.0
        self.starved: set[str] = set()  # ships already told that their shields get too little power
        self.health = Low(0.35, 0.5)
        self.weak, self.weak_at = None, -1e9
        self.borders: dict = {}  # armistice and law: [the one that counts, a new one, since when]
        self.border_said, self.line, self.line_at, self.zone_told = -1e9, "", -1e9, ""  # a line about a border waits for its turn
        self.cut_at = -1e9  # when you last switched the engines or the power off on the panel

    def reset(self, ship, now: float) -> None:
        self.ship, self.since, self.old = ship, now, {}
        self.shields, self.shields_out = Low(0.3, 0.5), Low(0.02, 0.15)
        self.hull, self.critical = Low(0.6, 0.65), Low(0.3, 0.35)
        self.fuel, self.quantum_fuel = Low(0.2, 0.3, 1.0), Low(0.15, 0.25, 1.0)
        self.mode_at = now
        self.missile_at = self.lock_at = -1e9  # when the light last showed one
        self.lock_from: float | None = None
        self.lock_said = False
        self.shields_gone = self.boost_said = False
        self.engines_out: float | None = None  # when they quit by themselves
        self.stopped: float | None = None  # when they went off, for whatever reason
        self.moving_at = self.fought_at = self.critical_at = -1e9
        self.lost: set[int] = set()  # the shield sides that are gone
        self.filling = True  # shields that were just switched on start from nothing
        self.hulls: list[tuple] = []  # (when, how much) over the last two seconds
        self.down_at = -1e9  # shields down was said
        self.blow: tuple = (-1e9, None)  # a big part of the hull gone at once
        self.sides, self.short, self.short_at = [], False, None  # some stop short of full: too little power
        self.still_bare = False  # switched off since a fight that is over
        self.had_shields, self.bare_at, self.bare = False, None, 0  # shields switched off in the air: 1 told, 2 told in a fight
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
        ship = (d.get("sh"), d.get("mk")) if d.get("v") else None  # long names run on over the maker's line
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
                self.stopped = None if c[1] or quiet else now
                say.append("engines_on" if c[1] else "engines_off")
            # Off while you move through the air or space is a failure, not parking. A docked ship stands still, a rover
            # never counts as landed, and what you switched off yourself needs no alarm; falling still gets the banner.
            if abs(d.get("sp") or 0) > 3:
                self.moving_at = now
            up = not d.get("ld") and not d.get("gr") and (d.get("ar") == 2 or d.get("rh", 1e9) > 5)
            if engines or not up:
                self.stopped = self.engines_out = None
            elif self.stopped is not None and now - self.moving_at < 1:
                own = -0.5 <= self.stopped - self.cut_at < OWN_CUT
                if not own or d.get("ar") != 2:
                    self.engines_out = now
                    if not own:
                        say.insert(say.index("engines_off") if "engines_off" in say else len(say), "alarm")
                self.stopped = None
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

            lamps = d.get("an") or [0] * 10
            if max(lamps[HIT], lamps[9]) & 3 >= AMBER:
                self.fought_at = now
            nav = d.get("mm") == "NAV"  # everything else counts as ready to fight: SCM, stealth, a tank without such modes
            if (c := self.changed("generators", d.get("so"))) and c[1]:  # just switched on: they charge from nothing
                self.shields.said = self.shields_out.said = self.filling = True
                self.mode_at = now
            if nav:
                self.shields_out.said = False  # back from NAV with nothing left is worth saying again
            # Shields also fall when they are switched off or the ship goes to NAV: only a steady ship out of NAV counts.
            steady, level = not nav and now - self.mode_at > 5 and d.get("so") and d.get("sf"), d.get("sv") or 0
            if steady and not self.filling:
                if self.shields_out.crossed(level, quiet):
                    self.shields.said = True
                    self.down_at = now
                    out += ["alarm", "shields_down"]
                elif self.shields.crossed(level, quiet):
                    out.append("shields_low")
            if self.filling and (level > 0.15 or now - self.fought_at < FIGHT):
                self.filling = False
                self.shields_out.said = level > 0.15 or now - self.down_at < 90  # shot at before they were up: that is worth the alarm
            charging = (d.get("ld") or self.filling) and now - self.fought_at > FIGHT  # starting up is no alarm, also when you lift off early
            self.shields_gone = bool(steady) and not charging and level <= (0.15 if self.shields_gone else 0.02)
            # Some of the four sides. All four empty is SHIELDS DOWN, and four that are equal are only charging.
            sides, lost = d.get("sf") or [], set()
            if steady and not charging and not self.shields_gone and len(sides) == 4 and max(sides) - min(sides) >= (0.03 if self.lost else 0.1):
                lost = {i for i, left in enumerate(sides) if left <= (0.15 if i in self.lost else 0.02)}
            if lost - self.lost and not self.shields.said:
                out.append("shields_low")
            self.lost = lost
            # Sides that stop short though the ship calls its shields full: not enough power for them (a 600i, 12-25).
            short = steady and len(sides) > 1 and level >= 0.99 and min(sides) < 0.95 and sides == self.sides
            self.short_at = (self.short_at or now) if short else None
            self.sides = sides
            if self.short_at and now - self.short_at > 8:
                if not self.short and d.get("sh") not in self.starved:
                    self.starved.add(d.get("sh"))
                    weak = [x for x in sides if x < 0.95]
                    self.news = (now, ["SHIELDS SHORT OF POWER", f"{len(weak)} side{'s stop' if len(weak) > 1 else ' stops'} at {100 * min(weak):.0f}%. Add shield power", AMBER])
                self.short = True
            elif min(sides or [0]) >= 0.95:
                self.short = False
            # Switched off in the air: a line, and in a fight the same alarm as shields that were shot away.
            self.had_shields = bool(self.had_shields or d.get("so"))
            if d.get("so") or nav or d.get("ld") or not engines or not self.had_shields:
                self.bare_at, self.bare, self.still_bare = None, 0, False
            else:
                self.bare_at = now if self.bare_at is None else self.bare_at
                fight = now - self.fought_at < FIGHT
                if now - self.bare_at > 3 and self.bare < 1 + fight:
                    self.bare = 1 + fight
                    if fight:
                        self.down_at = now
                        out += ["alarm", "shields_down"]
                    else:
                        self.news = (now, ["SHIELDS OFF", "Tap Shields to switch them on", AMBER])
                elif self.bare == 2 and not fight:  # the fight is over: the next attack is a new alarm, and until then it stays up in amber
                    self.bare, self.still_bare = 1, True
            boost = d.get("br") or 0
            if boost > 0.35:
                self.boost_said = False
            if d.get("bc") and not nav and not d.get("gn") and not self.boost_said:  # a tone; the bar on Combat shows the rest
                self.boost_said = True
                out += [] if quiet else ["boost_low"]
            hull = d.get("hu")
            self.hulls = [(at, was) for at, was in self.hulls if now - at < 2] + ([] if hull is None else [(now, hull)])
            if self.hulls and hull is not None and not quiet and (gone := max(was for _, was in self.hulls) - hull) >= 0.1:
                if now - self.blow[0] > 5:
                    if hull > self.critical.line:  # below that there is a worse alarm
                        out.append("hull_damaged")
                    self.hull.said = True
                    self.blow = (now, None)
                self.blow = (self.blow[0], [f"HULL {100 * hull:.0f}%", f"Lost {100 * gone:.0f}% at once", RED if hull < 0.3 else AMBER])
            if self.critical.crossed(d.get("hu"), quiet):
                self.hull.said = True
                self.critical_at = now
                out += ["alarm", "hull_critical"]
            elif self.hull.crossed(d.get("hu"), quiet) and now - self.blow[0] > 5:
                out.append("hull_damaged")
            if self.fuel.crossed(d.get("h2") if engines else None, quiet, now):  # reads empty while the engines are off
                out.append("fuel_low")
            if self.quantum_fuel.crossed(d.get("qf"), quiet, now):
                out.append("quantum_fuel_low")
            # Seen live 12-23: the light is steady red while somebody has a lock on you, and flashes while a missile flies.
            # One line for each missile and each lock, however long it lasts or however soon it comes after the last one.
            light = lamps[9]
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
        health = d.get("hp") or [None, "-"]
        hurt = d.get("a") and health[1] not in ("-", "0") and not d.get("dn")
        if self.health.crossed(health[0] if hurt else None, False):
            self.weak_at = now
            out.append("alarm")
        self.weak = ["HEALTH LOW", f"{health[1]}% left", RED] if hurt and self.health.said and now - self.weak_at < 10 else None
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
        # Only the game's log knows when a contract ends: one of one objectives done is often just the first step.
        if (done := d.get("cf")) and done[0] != self.done:  # only sent for a few seconds after it happened
            self.done = done[0]
            out += ["contract_done"] if done[2:] != [0] else []  # nothing to cheer when it paid nothing
            self.news = (now, ["CONTRACT COMPLETE", done[1], GREEN] if done[2:] != [0] else ["CONTRACT CLOSED", done[1], AMBER])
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
            calm = now - self.fought_at > 60  # no green sign of safety right after somebody shot at you
            if zone[1] and ship:  # leaving one is only said: the game shows it too, and too many lines teach you to look past them
                self.news = (now, ["ARMISTICE ZONE", "Do not fire here", GREEN if calm else AMBER])
        if line:
            self.line, self.line_at = line, now
        busy = now - max(self.missile_at, self.lock_at) < 5
        if self.line and ship and not busy and now - self.border_said > 10:  # the newest one, so the last word is always true
            if self.line != self.zone_told and now - self.line_at < 15:
                self.border_said = now
                out.append(self.line)
                self.zone_told = self.line if self.line.startswith("zone") else self.zone_told
            self.line = ""

    def show(self, d: dict, now: float) -> None:
        """The one thing to look at now, worst first."""
        self.banner = None
        passed, self.shown_at = now - self.shown_at, now
        if self.news[1] is not self.news_seen[0]:
            self.news_seen = (self.news[1], now)
        if now - self.missile_at < LINGER:
            do = "" if "cd" not in d or d.get("gn") else ": NO DECOYS" if d["cd"] == "0" else ": DROP DECOYS"
            self.banner = ["MISSILE" + do, f"Decoys {d.get('cd', '-')}     Noise {d.get('cn', '-')}", RED + 4]
        # In space it goes after a while, as you may drift on purpose. So it does once you lie still: not every wreck counts as landed.
        elif self.engines_out is not None and now - (self.engines_out if d.get("ar") == 2 else max(self.engines_out, self.moving_at)) < 10:
            how = "The pilot has to restart them" if d.get("gn") else "Tap Engines once to restart" if d.get("pw") else "Tap Power, then Engines"
            self.banner = ["ENGINES OUT", how, RED + 4]
        elif now - self.lock_at < LINGER:
            self.banner = ["LOCK ON YOU", "Someone is aiming missiles at you", RED]
        elif now - self.critical_at < 10:
            self.banner = ["HULL CRITICAL", f"{100 * (d.get('hu') or 0):.0f}% left", RED]
        elif self.shields_gone or self.bare == 2 or len(self.lost) == 4:
            self.banner = ["SHIELDS OFF" if self.bare else "SHIELDS DOWN", f"Hull {100 * d['hu']:.0f}%" if "hu" in d else "", RED]
        elif len(self.lost) == 3:
            good = next(name for i, name in enumerate(SIDES) if i not in self.lost)
            self.banner = [f"{good} SHIELD ONLY", "Turn that side to them", RED]
        elif self.lost:  # every one of them: turning one away could show them another
            names = [SIDES[i] for i in sorted(self.lost)]
            self.banner = [" + ".join(names) + (" DOWN" if len(names) > 1 else " SHIELD DOWN"), "Turn " + ("those sides" if len(names) > 1 else "that side") + " away from them", RED]
        elif self.weak:
            self.banner = self.weak
        elif now - self.blow[0] < 5 and self.blow[1]:
            self.banner = self.blow[1]
        elif now - self.news[0] < NEWS:
            self.banner = self.news[1]
        elif self.engines_out is not None and (d.get("ar") == 2 or now - self.moving_at < 10):  # still dead: a calm line until they run, you land or you leave the seat
            hull = f", hull {100 * d['hu']:.0f}%" if "hu" in d else ""
            self.banner = ["NO ENGINES" if d.get("pw") else "NO POWER", ("The pilot has to restart it" if d.get("gn") else "Tap Engines" if d.get("pw") else "Tap Power, then Engines") + hull, AMBER]
        elif self.still_bare:  # until they are on, or you land or leave in NAV
            self.banner = ["SHIELDS OFF", "Tap Shields to switch them on", AMBER]
        # A line of news that something more urgent covers waits for its turn, but not for ever.
        if self.banner is not self.news[1] and now - self.news[0] < NEWS and now - self.news_seen[1] < 60:
            self.news = (self.news[0] + passed, self.news[1])
