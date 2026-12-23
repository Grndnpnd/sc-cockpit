"""Which tabs the panel shows, and when it changes tab by itself.

Everything here is worked out from what the game sends: the seat you are in, the mode the ship is in, and
whether you are shooting or being hit. The panel only draws the list it is given.

- A change of seat, or going into missile, scan, mining or salvage mode, always brings up the matching tab.
- Shooting or being hit brings up Combat, unless you have picked a tab yourself since the last change.
- The All tab is never left by itself.
"""

from __future__ import annotations

import time

FLIGHT, SHIP, PILOT, ALL, COMBAT, JOB = range(6)  # page numbers in panel/src/ui.cpp
ROLES = ("auto", "pilot", "gunner", "crew", "everything")
JOBS = {"mining": ("MINING", "pickaxe"), "salvage": ("SALVAGE", "recycle"), "scanning": ("SCAN", "magnify")}
SETTLE = 10.0  # getting in or out of a seat takes a few seconds in which the game sends no ship
HIT_SHOWS = 30.0  # keep Combat this long after a hit, whatever mode the ship is in

# What the All tab leaves out where it cannot work.
PEOPLE = {"player", "player_choice", "player_emotes", "player_input_optical_tracking"}
GUNNER_HIDES = {"player_emotes", "spaceship_movement", "spaceship_quantum", "spaceship_docking", "spaceship_mining",
                "spaceship_salvage"}


def word(value, prefix: str) -> str:
    return (value or "").replace(prefix, "").lower()


class Tabs:
    def __init__(self):
        self.role = "auto"
        self.place = "menu"  # menu, foot, pilot, gunner, crew
        self.left_at = 0.0
        self.mode = ""
        self.mode_at = self.hit_at = -1e9
        self.guns: tuple = ()
        self.dropped: float | None = None
        self.hull = self.shield = None
        self.go = [0, FLIGHT, 0]  # number (goes up at every jump), page, 1 if it may overrule the user's own pick

    def cycle_role(self) -> str:
        self.role = ROLES[(ROLES.index(self.role) + 1) % len(ROLES)]
        return self.role

    def jump(self, page: int, firm: bool) -> None:
        self.go = [self.go[0] + 1, page, int(firm)]

    # -- what the game says ------------------------------------------------------------------------------
    def find_place(self, st: dict, now: float) -> str:
        actor = (st.get("actor") or {}).get("state") or {}
        ship = (st.get("vehicle") or {}).get("state") or {}
        if not st.get("actor"):
            return "menu"
        if not ship:
            if word(actor.get("locomotion"), "ACTOR_LOCOMOTION_STATE_") != "seated":
                self.left_at = 0.0
                return "foot"
            self.left_at = self.left_at or now  # between seats: keep what was there
            return self.place if now - self.left_at < SETTLE else "foot"
        self.left_at = 0.0
        role = word(actor.get("crew_role"), "ACTOR_CREW_ROLE_")
        seat = (actor.get("seat_name") or "").lower()
        if role == "unspecified" and self.place in ("pilot", "gunner", "crew"):
            return self.place
        if role in ("", "pilot", "unspecified") and "gunner" not in seat and "turret" not in seat:
            return "pilot"
        guns = (st.get("weapons") or {}).get("weapons")
        return "gunner" if st.get("turret") or role == "gunner" or "gunner" in seat or "turret" in seat or guns else "crew"

    def fired(self, st: dict, mode: str, now: float) -> bool:
        """A shot shows as guns that were ready, are not for a moment, and are again."""
        guns = tuple(bool(w.get("ready_to_fire")) for w in (st.get("weapons") or {}).get("weapons") or [])
        before, self.guns = self.guns, guns
        if len(guns) != len(before) or not guns or now - self.mode_at < 1.5 or mode in ("missile", "scanning"):
            self.dropped = None
            return False
        if sum(guns) < sum(before):
            self.dropped = now
        elif sum(guns) > sum(before) and self.dropped is not None:
            quick, self.dropped = now - self.dropped < 1.0, None
            return quick
        return False

    def was_hit(self, ship: dict, now: float) -> bool:
        lamps = ship.get("annunciators") or {}
        alarm = any(word(lamps.get(k), "ANNUNCIATOR_STATE_").startswith(("minor", "major")) for k in ("hit", "misl"))
        hull, before = ship.get("health"), self.hull
        self.hull = hull
        hurt = None not in (hull, before) and hull < before - 0.002
        # Shields also fall when they are switched off or the ship goes to NAV, so only count a steady ship in SCM.
        shield, before = (ship.get("shields") or {}).get("level"), self.shield
        self.shield = shield
        scm = word((ship.get("master_mode") or {}).get("mode"), "VEHICLE_MASTER_MODE_") == "scm"
        powered = (ship.get("power") or {}).get("shield_generators")
        drained = (scm and powered and now - self.mode_at > 5 and None not in (shield, before)
                   and before > 0.05 and 0.01 < before - shield)
        return bool(ship) and (alarm or hurt or bool(drained))

    # -- what to show ------------------------------------------------------------------------------------
    def update(self, st: dict, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        actor = (st.get("actor") or {}).get("state") or {}
        ship = (st.get("vehicle") or {}).get("state") or {}
        mode = word(actor.get("operator_mode"), "ACTOR_OPERATOR_MODE_") if ship else ""
        old_place, old_mode = self.place, self.mode
        self.place = self.find_place(st, now)
        if mode != old_mode or self.place != old_place:
            self.mode, self.mode_at = mode, now
        shot, hit = self.fired(st, mode, now), self.was_hit(ship, now)
        if hit:
            self.hit_at = now

        place = self.place if self.role == "auto" else {"everything": "pilot"}.get(self.role, self.role)
        armed = bool((st.get("weapons") or {}).get("weapons"))
        fight = place == "gunner" or self.role in ("pilot", "everything") or (
            place == "pilot" and ((armed and mode in ("combat", "turret")) or mode == "missile" or now - self.hit_at < HIT_SHOWS))
        job = mode if mode in JOBS and place in ("pilot", "gunner", "crew") else ""
        tabs = {"foot": [PILOT], "menu": [FLIGHT, SHIP, PILOT], "pilot": [FLIGHT, SHIP, PILOT],
                "gunner": [SHIP, PILOT], "crew": [SHIP, PILOT]}[place]
        if fight:
            tabs = [COMBAT] + tabs if place == "gunner" else [FLIGHT, COMBAT] + tabs[1:]
        if job:
            tabs.insert(1, JOB)
        tabs = [t for t in tabs if not (len(tabs) > 4 and job and t == COMBAT)] + [ALL]  # five is what fits

        home = {"foot": PILOT, "menu": FLIGHT, "pilot": FLIGHT, "gunner": COMBAT, "crew": SHIP}
        if self.place != old_place:
            if home[self.place] in tabs and "menu" not in (old_place, self.place) or self.place == "pilot":
                self.jump(home[self.place] if home[self.place] in tabs else tabs[0], True)
        elif mode != old_mode and job:
            self.jump(JOB, True)
        elif mode != old_mode and mode == "missile" and COMBAT in tabs:
            self.jump(COMBAT, True)
        elif (shot or hit) and COMBAT in tabs:
            self.jump(COMBAT, False)

        names = {FLIGHT: ("FLIGHT", "speedometer"), SHIP: ("SHIP", "engine"), PILOT: ("PILOT", "account"),
                 ALL: ("ALL", "tune"), COMBAT: ("TURRET" if place == "gunner" else "COMBAT", "crosshairs"),
                 JOB: JOBS.get(job, ("", "tune"))}
        return {"tabs": [[t, *names[t]] for t in tabs], "go": list(self.go), "place": place, "job": job,
                "fight": "turret" if place == "gunner" else "combat"}

    def allowed(self, view: dict, category: str, jobs: list[str]) -> bool:
        """Whether the All tab should offer this group of actions now."""
        place = view["place"]
        if self.role == "everything" or place == "menu":
            return True
        if place == "foot":
            return category in PEOPLE
        if category in ("spaceship_mining", "spaceship_salvage"):
            return place == "pilot" and category.removeprefix("spaceship_") in {*jobs, view["job"]}
        return category not in (GUNNER_HIDES if place in ("gunner", "crew") else {"player_emotes"})
