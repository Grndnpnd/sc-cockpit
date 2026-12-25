"""Which tabs the panel shows, and when it changes tab by itself.

Everything here is worked out from what the game sends: the seat you are in, the mode the ship is in, and
whether you are shooting or being hit. The panel only draws the list it is given.

- A change of seat, or going into missile or scan mode, always brings up the matching tab.
- Mining and salvage have no tab: their buttons are on the Ship page, which comes up once you have been in the mode for
  a moment, and goes away again if it came by itself. Tapping a mode button there never takes you anywhere. In those
  ships scan mode works the same way.
- The game's HIT and MISL lights bring up Combat: every new missile, and the first hit of a fight, even if you picked
  another tab. Later hits and your own shots do so only if you have not picked one since. Nothing else counts: hull and
  shields also fall when you scrape a hangar or switch the shields off.
- A fight is over after 45 seconds without a hit, a lock, a missile or a shot. If Combat came up by itself, the page you fly
  or work with then comes back.
- In NAV, or while a jump is lining up, no hit or missile takes the page: you are leaving, and need the quantum slider.
  Going to NAV during a fight brings up Flight, where the slider is.
- Tabs that come and go are on the left, so the others never move.
- The All tab is never left by itself.
"""

from __future__ import annotations

import time

FLIGHT, SHIP, PILOT, ALL, COMBAT, JOB = range(6)  # page numbers in panel/src/ui.cpp
ROLES = ("auto", "pilot", "gunner", "crew", "everything")
JOBS = ("mining", "salvage", "scanning")
SETTLE = 10.0  # getting in or out of a seat takes a few seconds in which the game sends no ship
QUIET = 45.0  # a fight is over after this long without one: lulls in a recorded fight were 20 to 35 s
BORDER = 1.0  # guns blink up to 0.6 s before the game says you crossed an armistice border, so wait before calling it a shot
TAP = 2.0  # a mode change this soon after a mode button on the panel came from that button
DWELL, CYCLE = 0.8, 1.5  # stay in a mode this long before the page follows; longer while stepping with the panel's button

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
        self.mode_at = self.hit_at = self.fought = self.missile_at = self.border_at = -1e9
        self.tapped = self.cycled = -1e9  # the panel's own mode buttons: one mode, or step to the next
        self.due = False  # an attack that has not brought up Combat yet
        self.busy_at, self.came = -1e9, False  # the last hit, lock or shot; Combat came up by itself
        self.then: tuple | None = None  # (when, page, firm): where to go if the mode lasts
        self.brought = False  # the Ship page came up by itself
        self.armistice = None
        self.nav = False
        self.shot_at: float | None = None  # a shot that may still turn out to be a border
        self.guns: tuple = ()
        self.dropped: float | None = None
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
        if len(guns) != len(before) or not guns or now - self.mode_at < 1.5 or now - self.border_at < 2 or mode in ("missile", "scanning"):
            self.dropped = None
            return False
        if sum(guns) < sum(before):
            self.dropped = now
        elif sum(guns) > sum(before) and self.dropped is not None:
            quick, self.dropped = now - self.dropped < 1.0, None
            return quick
        return False

    def jump_away(self) -> None:
        self.then, self.brought, self.came = None, False, False

    # -- what to show ------------------------------------------------------------------------------------
    def update(self, st: dict, now: float | None = None, jobs: list[str] = ()) -> dict:
        """`jobs` is what the ship is made for: if anything, its mode buttons are on the Ship page."""
        now = time.monotonic() if now is None else now
        actor = (st.get("actor") or {}).get("state") or {}
        ship = (st.get("vehicle") or {}).get("state") or {}
        mode = word(actor.get("operator_mode"), "ACTOR_OPERATOR_MODE_") if ship else ""
        old_place, old_mode = self.place, self.mode
        self.place = self.find_place(st, now)
        if mode != old_mode or self.place != old_place:
            self.mode, self.mode_at = mode, now
        zone = (actor.get("location") or {}).get("armistice_zone")
        if zone != self.armistice:
            self.armistice, self.border_at, self.shot_at = zone, now, None  # guns blink at the border
        if self.fired(st, mode, now):
            self.shot_at = self.shot_at or now
        shot = self.shot_at is not None and now - self.shot_at >= BORDER
        if shot:
            self.shot_at = None

        lamps = {k: word(v, "ANNUNCIATOR_STATE_") for k, v in (ship.get("annunciators") or {}).items()}
        hit, missile = any(lamps.get(k, "").startswith(("minor", "major")) for k in ("hit", "misl")), lamps.get("misl") == "major_flashing"
        drive = word((ship.get("quantum_travel") or {}).get("state"), "QUANTUM_TRAVEL_STATE_")
        was_nav, self.nav = self.nav, word((ship.get("master_mode") or {}).get("mode"), "VEHICLE_MASTER_MODE_") == "navigation"
        fighting = bool(ship) and not self.nav and drive not in ("aligning", "traveling")
        leaving = self.nav and not was_nav and now - max(self.fought, self.busy_at) < QUIET
        if hit or shot or self.shot_at is not None:
            self.busy_at = now
        if hit:
            self.due |= (missile and now - self.missile_at > 2) or (fighting and now - self.fought > QUIET)
            self.hit_at = now
            if fighting:
                self.fought = now
        elif now - self.hit_at > 5:
            self.due = False
        if missile:
            self.missile_at = now

        place = self.place if self.role == "auto" else {"everything": "pilot"}.get(self.role, self.role)
        armed = bool((st.get("weapons") or {}).get("weapons"))
        fight = place == "gunner" or self.role in ("pilot", "everything") or (
            place == "pilot" and ((armed and mode in ("combat", "turret")) or mode == "missile" or (now - self.fought < QUIET and not self.nav)))
        job = mode if mode in JOBS and place in ("pilot", "gunner", "crew") else ""
        tabs = {"foot": [PILOT], "menu": [FLIGHT, SHIP, PILOT], "pilot": [FLIGHT, SHIP, PILOT],
                "gunner": [SHIP, PILOT], "crew": [SHIP, PILOT]}[place]
        if fight:
            tabs = [COMBAT] + tabs
        on_ship = bool(job) and (job != "scanning" or bool(jobs))
        if job and not on_ship:
            tabs.insert(0, JOB)
        if len(tabs) > 4:  # with All, five is what fits
            tabs.remove(JOB if now - self.fought < QUIET else COMBAT)
        tabs.append(ALL)

        home = {"foot": PILOT, "menu": FLIGHT, "pilot": SHIP if on_ship else FLIGHT, "gunner": SHIP if on_ship else COMBAT, "crew": SHIP}
        jumps = self.go[0]
        if self.place != old_place:
            self.jump_away()
            if home[self.place] in tabs and "menu" not in (old_place, self.place) or self.place == "pilot":
                self.jump(home[self.place] if home[self.place] in tabs else tabs[0], True)
                self.brought = self.place == "pilot" and on_ship
        elif leaving and place == "pilot":
            self.jump_away()
            self.jump(FLIGHT, True)
            self.fought = -1e9  # hit again after dropping back to SCM: that is a new attack
        elif mode != old_mode and mode == "missile" and COMBAT in tabs:
            self.jump_away()
            self.jump(COMBAT, True)
            self.came, self.busy_at = True, now
        elif mode != old_mode and JOB in tabs:
            self.jump_away()
            self.jump(JOB, True)
        elif fighting and COMBAT in tabs and (self.due or hit or shot):
            if self.due:
                self.jump_away()
            self.jump(COMBAT, self.due)
            self.due, self.came = False, True
        elif self.came and now - self.busy_at > QUIET and place == "pilot" and mode != "missile":
            self.jump_away()
            self.jump(SHIP if on_ship else FLIGHT, False)
            self.brought = on_ship
        elif self.then and now >= self.then[0]:
            self.brought = self.then[1] == SHIP
            self.jump(*self.then[1:])
            self.then = None
        if mode != old_mode and self.place == old_place:
            if now - self.tapped <= TAP or leaving or self.go[1:] == [COMBAT, 1] and self.go[0] != jumps:
                self.then, self.brought = None, False  # Combat still goes back after a fight if it came by itself
            elif on_ship:
                self.then = (now + (CYCLE if now - self.cycled <= TAP else DWELL), SHIP, True)
            else:
                back = COMBAT if now - self.fought < QUIET and not self.nav else FLIGHT
                self.then = (now + DWELL, back, False) if self.brought and mode != "missile" else None

        names = {FLIGHT: ("FLIGHT", "speedometer"), SHIP: ("SHIP", "engine"), PILOT: ("PILOT", "account"),
                 ALL: ("ALL", "tune"), COMBAT: ("TURRET" if place == "gunner" else "COMBAT", "crosshairs"),
                 JOB: ("SCAN", "magnify")}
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
            job = category.removeprefix("spaceship_")
            return job == view["job"] or place == "pilot" and job in jobs
        return category not in (GUNNER_HIDES if place in ("gunner", "crew") else {"player_emotes"})
