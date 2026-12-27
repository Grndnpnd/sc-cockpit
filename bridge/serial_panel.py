"""The hardware panel (ESP32-P4, panel/), over its USB cable or, without a cable, over Wi-Fi (panel_link.py).

The panel only draws, so everything it shows is worked out here: `digest` turns the bridge's
snapshot into short, ready-to-draw values. Edit buttons.json to change the buttons on the
pages; restart the bridge to load it, no flashing needed. Its "tools" are the Ship page's right-hand
buttons in a mining, salvage, refuelling or cargo ship, "swap" what takes the place of buttons that mean nothing
in a ground vehicle or a power suit, and "voice" the spoken commands.
Which tabs show is in tabs.py, which sounds play in callouts.py, what is remembered about a ship in memory.py.
"""

from __future__ import annotations

import asyncio
import base64
import functools
import json
import random
import re
import threading
import time
import unicodedata
from pathlib import Path

import panel_link
from callouts import Callouts
from memory import FILE as MEMORY
from memory import Memory
from panel_link import UsbLink, WifiLink, find_port, open_port  # noqa: F401 (the test tools use open_port)
from spots import MOST as MOST_SPOTS
from tabs import ALL, COMBAT, FLIGHT, JOB, PILOT, SHIP, Tabs, kind

BUTTONS_FILE = Path(__file__).resolve().parent / "buttons.json"

ANN_KEYS = ("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl")
# Game category -> (tab name, icon), in the order a pilot wants them.
CATEGORIES = {
    "spaceship_movement": ("Flight", "airplane-takeoff"), "spaceship_power": ("Power", "power"),
    "spaceship_weapons": ("Weapons", "pistol"), "spaceship_general": ("Ship", "engine"),
    "spaceship_quantum": ("Quantum", "rocket-launch"), "seat_general": ("Seat", "seat"),
    "lights_controller": ("Lights", "car-light-high"), "spaceship_scanning": ("Scan", "magnify"),
    "spaceship_radar": ("Radar", "radar"), "spaceship_mining": ("Mining", "pickaxe"),
    "spaceship_salvage": ("Salvage", "recycle"), "spaceship_docking": ("Docking", "link-variant"),
    "spaceship_target_hailing": ("Hail", "phone"), "player": ("Player", "account"),
    "player_choice": ("Inventory", "bag-personal"), "player_input_optical_tracking": ("VR", "virtual-reality"),
    "player_emotes": ("Emotes", "emoticon-outline"), "vehicle_tractor": ("Tractor", "link-variant"),
}
# Material Design Icons in the panel's font. To add one: put it here and in tools/make_fonts.sh, then flash.
ICONS = {name: chr(int(code, 16)) for name, code in (pair.split(":") for pair in """
airplane-landing:F05D4 airplane-takeoff:F05D5 car-light-high:F0C4C lightbulb-on:F06E8 door-open:F081C door-sliding:F181E
lock:F033E lock-open-variant:F0FC6 radio-tower:F043B swap-horizontal:F04E1 orbit:F0018 rocket-launch:F14DE power:F0425
engine:F01FA shield:F0498 pistol:F0703 ammunition:F0CE8 bullet:F0CF3 speedometer:F04C5 radar:F0437 heart-pulse:F05F6
water:F058C food-apple:F025B thermometer:F050F map-marker:F034E cellphone:F011C map:F034D flashlight:F0244
racing-helmet:F0D93 broom:F00E2 bag-personal:F0E10 flash:F0241 gauge:F029A pickaxe:F08B7 recycle:F044C
link-variant:F0339 phone:F03F2 account:F0004 emoticon-outline:F01F2 virtual-reality:F0894 seat:F0CC3 crosshairs:F01A3
magnify:F0349 minus:F0374 plus:F0415 chevron-triple-up:F0DBC chevron-double-down:F013C alert:F0026 cash:F0114
clipboard-text:F014D clock-outline:F0150 weather-windy:F059D radioactive:F043C compass:F018B tune:F062E turbine:F1A82
arrow-expand-vertical:F084F weight-lifter:F115D hand-wave:F1821 earth:F01E7 eject:F01EA exit-run:F0A48
numeric-1-box:F03A4 numeric-2-box:F03A7 numeric-3-box:F03AA chip:F061A laser-pointer:F1484 bomb:F0691 select-group:F0F82
arrow-left-bold:F0731 arrow-right-bold:F0734 arrow-collapse-horizontal:F084C arrow-expand-horizontal:F084E hammer:F08EA
atom:F0768 screen-rotation:F0475 axis-arrow:F0D49
""".split())}
# The ship's maker, by the start of its class name: the short name and the panel's accent colour. The colours stay clear
# of each other and of the amber, red and green that mean something.
MAKERS = {
    "ANVL": ("Anvil", 0x3FD0E6), "RSI": ("RSI", 0x4D8DFF), "AEGS": ("Aegis", 0x9C9BFF), "ORIG": ("Origin", 0xE6F0FF),
    "MISC": ("MISC", 0x2FE0C8), "DRAK": ("Drake", 0xC98A6B), "CRUS": ("Crusader", 0x8CCBFF), "ARGO": ("Argo", 0xC9E08A),
    "CNOU": ("Consolidated Outland", 0x7FA8A0), "ESPR": ("Esperia", 0xC77DFF), "BANU": ("Banu", 0xD8C49A),
    "XIAN": ("Aopoa", 0xF0B0F0), "XNAA": ("Aopoa", 0xF0B0F0), "GAMA": ("Gatac", 0xFF8FC0), "MRAI": ("Mirai", 0xE85FD0),
    "KRIG": ("Kruger", 0xB4B8F0), "TMBL": ("Tumbril", 0xB0AC62), "GRIN": ("Greycat", 0xD8F858), "GLSN": ("Grey's Market", 0xA08C94),
    "VNCL": ("Vanduul", 0x8A5CFF),
}
DEFAULT_ACCENT = 0x3FD0E6
SHIPS = Path(__file__).resolve().parent.parent / "assets" / "ships" / "panel"
EXTENDED = "+extended"  # the end of the name of a second picture, see tools/get_ships.py
PIECE = 1500  # bytes of picture per message; the same number is in the panel's main.cpp
DANGER = re.compile(r"eject|self_destruct|emergency_exit|jettison")
CUTS = re.compile(r"^v_power_(toggle|set_off|(toggle|set)_(thrusters|shields|weapons)(_off)?)$")  # can leave you helpless in the air
WORK = ("mining", "salvage", "refuel")
SYSTEMS = {"life_support": "life support", "coolers": "coolers", "sensors": "sensors"}  # only shown when one goes off, worst first
GUNS_OFF = ("missile", "scanning", *WORK)
TRIED = 10  # seconds in a mode before its buttons belong to that ship for good
FROZEN = 5  # seconds without the game's clock moving
IDLE_AFTER, MENU_AFTER = 60, 300  # seconds without a game, or at its menu, until the panel gets its moving stars and dims
OFF, GREEN, AMBER, RED = 0, 1, 2, 3


def plain(text) -> str:
    """The panel's fonts only have basic letters, so accents and fancy quotes are simplified."""
    text = str(text or "")
    for fancy, simple in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'),
                          ("–", "-"), ("—", "-"), ("…", "...")):
        text = text.replace(fancy, simple)
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def tail(value, prefix: str) -> str:
    return (value or "").replace(prefix, "").replace("_", " ").lower()


def num(value, digits: int = 0, unit: str = "") -> str:
    if value in (None, ""):
        return "-"
    return f"{round(float(value), digits) + 0.0:.{digits}f}{unit}"  # + 0.0 turns -0.0 into 0.0


def real(value, digits: int = 3) -> float:
    return round(float(value or 0), digits) + 0.0


def ratio(value) -> float:
    return real(max(0.0, min(1.0, float(value or 0))))


def human(action: str) -> str:
    label = re.sub(r"^(v|foip)_", "", action)
    label = re.sub(r"^(ifcs|emote|salvage|weapon|mining)_", "", label)
    label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label).replace("_", " ").lower()
    for short, full in (("flightready", "flight ready"), ("qdrive", "quantum drive"), ("doorlocks", "door locks"),
                        ("portlocks", "port locks"), ("viewownplayer", "view own player"), ("atease", "at ease"),
                        ("cyclechannel", "cycle channel"), ("pc pit inventory", "inventory"), ("mobiglas", "mobiGlas"),
                        ("scanning trigger scan", "scan"), ("transform deploy", "wings or spindles out"),
                        ("transform retract", "wings or spindles in"), ("atc loading area request", "loading area"), ("atc request", "call ATC"), ("consumable", "consumable ")):
        label = label.replace(short, full)
    label = label.replace("gsafe", "G-safe").replace("gforce", "G-force").replace("gmeter", "G-meter")
    label = re.sub(r"\b(atc|hud|hmd|esp|vtol|pip|ui|scm|nav)\b", lambda m: m.group(0).upper(), label)
    return label if label.startswith("mobiGlas") else label[:1].upper() + label[1:]


# How wide the panel's 20 and 14 pixel letters are, from the space to the ~. dev/round3_test.py checks them against the fonts.
WIDE = {20: "5 5 8 13 12 17 13 4 6 6 10 12 5 7 5 8 12 12 12 12 12 12 12 12 12 12 5 5 12 12 12 10 16 13 13 12 14 12 12 13 14 6 12 13 11 17 14 14 "
            "13 14 13 12 12 14 13 19 12 12 12 7 8 7 11 12 10 11 12 10 12 12 8 12 12 5 5 11 6 18 12 12 12 12 8 10 8 12 11 16 11 11 10 8 6 8 12",
        14: "3 4 6 9 8 12 9 3 4 4 7 8 4 5 4 6 8 8 8 8 8 8 8 8 8 8 4 4 8 8 8 7 11 9 9 9 10 8 8 9 10 4 8 9 8 12 10 10 9 10 9 8 8 10 9 13 9 8 "
            "8 5 6 5 8 8 7 8 8 7 8 8 5 8 8 4 4 8 4 13 8 8 8 8 5 7 6 8 7 11 7 7 7 6 4 6 8"}
WIDE = {size: [int(n) for n in row.split()] for size, row in WIDE.items()}
NAME_WIDTH = 142  # pixels for the ship's name in the top bar, of 146


def width(text: str, size: int) -> int:
    return sum(WIDE[size][ord(c) - 32] for c in text if " " <= c <= "~")


def ship_name(name: str, maker: str, code: str) -> tuple[str, str]:
    """The top bar's two lines. "RSI Constellation Mk V Centaurus" is too long for one, and cut off it reads the same as every
    other Constellation, so the maker's name goes (the colour shows it) and what is left runs on over the second line."""
    name, maker = plain(name), plain(maker)
    short = MAKERS.get(code, (maker, 0))[0]
    for word in sorted({maker, short, code, "C.O.", *maker.split()[:1]} - {""}, key=len, reverse=True):
        if name.lower().startswith(word.lower() + " "):
            name = name[len(word) + 1:].strip()
            break
    words, first = re.sub(r"\b(Mk) (?=[IVX]+\b)", r"\1~", name).split(), ""
    while words and width((first + " " + words[0]).strip().replace("~", " "), 20) <= NAME_WIDTH:
        first = (first + " " + words.pop(0)).strip()
    while len(words) > 1 and width(" ".join(words).replace("~", " "), 14) > NAME_WIDTH:  # F7C-M Super (Hornet) Heartseeker Mk I: the end tells them apart
        words.pop(0)
    if words and first:
        return first.replace("~", " "), " ".join(words).replace("~", " ")
    return name, maker if width(maker, 14) <= NAME_WIDTH else short


def flags(action: dict) -> int:
    name = action.get("action_name", "")
    return (1 if action.get("holdable") else 0) | (2 if DANGER.search(name) else 6 if CUTS.search(name) else 0)  # 4: no red edge


def load_buttons() -> dict:
    return json.loads(BUTTONS_FILE.read_text(encoding="utf-8"))


# What the mode button on the Flight page says.
JOBS = {"combat": "GUNS", "missile": "MISSILE", "scanning": "SCAN", "quantum navigation": "QT", "inactive": "-"}


def deployed(state) -> int:
    word = tail(state, "VEHICLE_COMPONENT_DEPLOYMENT_STATE_")
    return GREEN if word == "deployed" else AMBER if word in ("deploying", "retracting") else OFF


def quantum(ship: dict, fuel, mode: str) -> list:
    """What the quantum slider says: [the next thing to do, 1 if sliding does something now]. The game sends the
    destination's name only during the jump, so calibration is what shows that you picked one."""
    travel = ship.get("quantum_travel") or {}
    drive = tail(travel.get("state"), "QUANTUM_TRAVEL_STATE_")
    spool, aim = float(travel.get("spool_ratio") or 0), float(travel.get("calibration_ratio") or 0)
    if not ship:
        return ["NO SHIP", 0]
    if drive == "traveling":
        return ["SLIDE TO DROP OUT", 1]
    if drive == "aligning":
        return ["LINING UP", 1]
    if not (ship.get("power") or {}).get("engines"):  # the game sends no quantum fuel then, as if there were no drive
        return ["START THE ENGINES" if (ship.get("power") or {}).get("powerplants") else "SWITCH POWER ON", 0]
    if not travel or fuel is None:
        return ["NO QUANTUM DRIVE", 0]
    if tail((ship.get("master_mode") or {}).get("mode"), "VEHICLE_MASTER_MODE_") != "navigation":
        return ["SWITCH TO NAV FIRST", 0]
    if fuel < 0.005:
        return ["NO QUANTUM FUEL", 0]
    if drive == "cooldown":
        return ["COOLING DOWN", 0]
    if spool < 0.995:
        return [f"SPOOLING {100 * spool:.0f}%", 0]
    if aim >= 0.995:
        return ["SLIDE TO ENGAGE", 1]
    if aim > 0:
        return [f"CALIBRATING {100 * aim:.0f}%", 0]
    # The game says nothing about a destination you picked but do not face yet, so this has to be right for both.
    return ["AIM AT DESTINATION" if mode == "quantum navigation" else f"TAP {JOBS.get(mode, mode[:7].upper())} UNTIL QT", 0]  # the mode button steps through them


def job_mode(snap: dict) -> str:
    return tail(((snap["state"].get("actor") or {}).get("state") or {}).get("operator_mode"), "ACTOR_OPERATOR_MODE_")


def model(class_name: str) -> str:
    """The ship itself, or the one it is a version of (misc_prospector_pirate), but never just a similar one."""
    ship = class_name.lower()
    known = find_ship(ship)
    return known if ship == known or ship.startswith(known + "_") else ship


def ship_jobs(snap: dict, buttons: dict, session: dict) -> list[str]:
    """Mining, salvage and refuelling: the two at most that the ship you are in is made for, or that you have done in it."""
    ship = (((snap["state"].get("vehicle") or {}).get("state") or {}).get("class_name") or "").lower()
    if not ship:
        session.pop("trying", None)  # time out of the seat does not count
        return []
    mode, memory = job_mode(snap), session.get("memory")
    used = session.setdefault("jobs", {})
    if ship not in used:
        used[ship] = {j for j in memory.get(ship, "jobs", []) if j in WORK} if memory else set()
    if session.get("trying", ())[:2] != (ship, mode):
        session["trying"] = (ship, mode, snap["server_time"])
    if mode in WORK and mode not in used[ship] and snap["server_time"] - session["trying"][2] >= TRIED:  # not just stepping past it
        used[ship].add(mode)
        if memory:
            memory.put(ship, "jobs", sorted(used[ship]))
    made = {j for j in WORK if model(ship) in buttons["tools"][j]["ships"]}
    best = sorted(made | used[ship] | {mode} & {*WORK}, key=lambda j: (j != mode, j not in made, WORK.index(j)))[:2]
    return [j for j in WORK if j in best]


def fit(snap: dict, buttons: dict, session: dict) -> dict:
    """buttons.json for the ship you are in: nothing on a page for a part it does not have. The game leaves out the state of a
    part that is not there (seen in 84,000 recorded frames: always sent or never). Out of a ship, the pages keep what they had."""
    ship = (snap["state"].get("vehicle") or {}).get("state") or {}
    if not ship.get("class_name"):
        return session.get("fit", (None, buttons))[1]
    state = (ship.get("flight") or {}).get("state") or {}
    has = {part: state.get(part) is not None for part in ("vtol", "transformation")}
    cargo = model(ship["class_name"]) in buttons["tools"]["cargo"]["ships"]
    key = (kind(ship), *has.values(), cargo, bool(snap.get("boom")))
    if session.get("fit", (None,))[0] == key:
        return session["fit"][1]
    swaps = {**buttons["swap"]["ground"], **(buttons["swap"]["suit"] if key[0] == "suit" else {})} if key[0] else {}

    def put(page: str, b: dict) -> dict:
        if swap := swaps.get(f"{page}:{b['action']}") or swaps.get(b["action"]):
            return swap
        if b["action"] == "v_vtol_toggle" and not has["vtol"]:
            if has["transformation"] and page != "cargo":  # a cargo ship has a button for that already
                return buttons["swap"]["spindles" if cargo else "wings"]
            return buttons["swap"]["no_vtol_on_ship_page" if page == "ship" else "no_vtol"]
        return b
    out = {**buttons, **{page: [put(page, b) for b in buttons[page]] for page in ("flight", "ship", "combat", "scan")}}
    out["pilot"] = [buttons["swap"]["seated"].get(b["action"], b) for b in buttons["pilot"]]
    if snap.get("boom"):  # the same button stops it
        out["pilot"] = [{**b, "label": "Stop it"} if b["action"] == "v_self_destruct" else b for b in out["pilot"]]
    out["tools"] = {k: {**group, "buttons": [put(k, b) for b in group["buttons"]]} if "buttons" in group else group
                    for k, group in buttons["tools"].items()}
    session["fit"] = (key, out)
    return out


def pick_tools(snap: dict, buttons: dict, session: dict) -> list[dict]:
    """The Ship page's right-hand column: twelve buttons for what the ship is made for. A vehicle without a job keeps its switches.

    At work the top four never change: Fly, the ship's job, Scan mode, and its second job or SCM/NAV. So the one you tap stays
    under your finger. The other eight follow the mode the ship is in. A cargo ship has one job, landing with cargo, so there
    all twelve stay. Out of a ship, the page keeps what it had. `buttons` comes from fit().
    """
    ship = (snap["state"].get("vehicle") or {}).get("state") or {}
    if not ship.get("class_name"):
        return session.get("tools", [])
    tools, jobs, drives = buttons["tools"], ship_jobs(snap, buttons, session), bool(kind(ship))
    mode, rows = job_mode(snap), []
    session["framed"] = 4 if jobs else 0  # how many of them are modes, which stand in a frame
    if jobs:
        mode = mode if mode in (*WORK, "scanning") else "flying"
        master = tail((ship.get("master_mode") or {}).get("mode"), "VEHICLE_MASTER_MODE_")
        switch = tools["driving"]["fourth"] if drives else {**tools["master"], "label": "In NAV" if master == "navigation" else "In SCM"}
        fly = "driving" if drives else "flying"
        top = [tools[k]["mode"] for k in (fly, jobs[0], "scanning")] + [tools[jobs[1]]["mode"] if len(jobs) > 1 else switch]
        eight = tools[fly if mode == "flying" else mode]["buttons"]
        last = [switch] if len(jobs) > 1 else eight[7:] or [tools["driving"]["last"] if drives else tools["limiter"]]
        rows = top + eight[:7] + last
    elif model(ship["class_name"]) in tools["cargo"]["ships"]:
        rows = tools["cargo"]["buttons"]
    elif not drives:
        rows = tools["plain"]["buttons"]
    session["tools"] = rows
    return rows


def game_time(snap: dict) -> float:
    """The game's own clock, in seconds: steadier than when a frame happened to arrive here."""
    return int((snap.get("header") or {}).get("game_time_unix_ms") or 0) / 1000 or snap["server_time"]


def jump_speed(travel: dict, now: float, session: dict) -> float:
    """How fast you really go in a quantum jump, in thousands of km/s. The game's speed stands still at about 1000 m/s
    then, so this is how much the distance left went down over the last second."""
    left, seen = travel.get("remaining_distance_m"), session.setdefault("left", [])
    if left is None:
        return 0.0
    if not seen or now > seen[-1][0]:
        seen.append((now, float(left)))
    while len(seen) > 2 and seen[-1][0] - seen[1][0] >= 1:
        seen.pop(0)
    (t0, d0), (t1, d1) = seen[0], seen[-1]
    return max(0.0, (d0 - d1) / (t1 - t0) / 1e6) if t1 - t0 > 0.2 else 0.0


def gun_groups(guns: list[dict], mode: str = "") -> list[list]:
    """Guns of one kind on one line: [name, maker, ready, powered, all of them, 1 if in the group you fire, status]."""
    groups: dict[tuple, list] = {}
    for gun in guns:
        parts = re.sub(r"_\d{6,}$", "", gun.get("name") or "").split("_")  # KLWE_LaserRepeater_S5_123456789012
        name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", " ".join(parts[1:] if len(parts) > 1 else parts)) or "Gun"
        chosen = int(bool(gun.get("contained_in_preset")))
        row = groups.setdefault((name, chosen), [plain(name), plain(parts[0]) if len(parts) > 1 else "", 0, 0, 0, chosen])
        row[2] += bool(gun.get("ready_to_fire"))
        row[3] += bool(gun.get("is_powered"))
        row[4] += 1
    for row in groups.values():
        if mode in GUNS_OFF:  # guns never fire in these modes, so do not show them as reloading
            row[2:4] = 0, 0
        row.append("off" if mode in GUNS_OFF else f"{row[2]} of {row[4]} ready" if row[3] else "no power")
    return sorted(groups.values(), key=lambda r: -r[5])[:5]


def digest(snap: dict, buttons: dict, session: dict | None = None, tools: list[dict] = (), view: dict | None = None,
           extra: dict | None = None) -> dict:
    """Everything the panel draws. `session` remembers the first aUEC balance seen, `view` is the tabs from
    tabs.py, and `extra` the buttons on the tabs that change: {"combat": rows, "job": rows}."""
    st = snap["state"]
    veh = (st.get("vehicle") or {}).get("state") or {}
    flight = veh.get("flight") or {}
    ins, settings, fstate = (flight.get(k) or {} for k in ("instruments", "settings", "state"))
    actor = st.get("actor") or {}
    astate, vit, env = (actor.get(k) or {} for k in ("state", "vitals", "environment"))
    weapons = st.get("weapons") or {}
    status = snap["link"]["status"]
    live = status == "live"

    # top bar
    out = {"t": "s", "ln": "demo" if snap["mock"] else "live" if live else "no data" if status == "stalled" else "no game",
           "lc": 2 if live else 1 if status in ("connecting", "stalled") else 0,
           "v": int(bool(veh)), "a": int(bool(actor))}
    on_foot = tail(astate.get("locomotion"), "ACTOR_LOCOMOTION_STATE_").capitalize()
    code = (veh.get("class_name") or "").split("_")[0].upper()
    out["sh"], out["mk"] = ship_name(veh.get("name"), veh.get("manufacturer"), code)
    out["sh"] = out["sh"] or (on_foot if actor else "At the menu" if live else "No game data")
    out["ac"] = MAKERS.get(code, ("", DEFAULT_ACCENT))[1]
    loc = astate.get("location") or {}
    places = [plain(p.get("display_name")) for p in loc.get("hierarchy") or [] if p.get("display_name")]
    out["lo"] = places[-1] if places else ""
    out["lp"] = " > ".join(places[:-1]) + (" - armistice" if loc.get("armistice_zone") else "")
    if actor and loc:
        out["zo"], out["lw"] = int(bool(loc.get("armistice_zone"))), plain((loc.get("jurisdiction") or {}).get("display_name"))
    debug = (st.get("game") or {}).get("debug") or {}
    if live and debug.get("server"):  # shown if you switch it on in the panel's settings
        server, net = debug["server"], debug.get("network") or {}
        frames, hitches = float(server.get("fps") or 0), int(server.get("hitch_count") or 0)
        out["si"] = [f"SERVER {frames:.0f} FPS", f"{float(net.get('ping_ms') or 0):.0f} MS" + (f"  {hitches} HITCH" if hitches else ""),
                      RED if frames < 5 else AMBER if frames < 10 else OFF]
    if astate.get("uec_balance") is not None:
        uec = int(astate["uec_balance"])
        start = session.setdefault("uec", uec) if session is not None else uec
        out["ue"], out["un"] = f"{uec:,}", uec
        out["ud"] = f"{uec - start:+,}" if uec != start else "no change yet"
    if money := snap.get("money"):
        out["me"] = [money["earned"], f"{money['earned']:,}", "-" if money["per_hour"] is None else f"{money['per_hour']:,}",
                     f"Spent {money['spent']:,}     Balance {out.get('ue', '-')}"]

    # flight
    mode = tail((veh.get("master_mode") or {}).get("mode"), "VEHICLE_MASTER_MODE_")
    out["mm"] = {"scm": "SCM", "navigation": "NAV"}.get(mode, mode[:7].upper() or "-")
    job = tail(astate.get("operator_mode"), "ACTOR_OPERATOR_MODE_") if veh else ""
    out["om"] = "DRIVE" if job == "flight" and kind(veh) else JOBS.get(job, job[:7].upper() or "-")
    boost = ins.get("boost") or {}
    travel = veh.get("quantum_travel") or {}
    jumping = tail(travel.get("state"), "QUANTUM_TRAVEL_STATE_") == "traveling"
    out["sp"] = real(ins.get("speed"), 1)
    if session is not None and not jumping:
        session.pop("left", None)
    elif session is not None and session.get("units"):  # firmware that can show another unit
        out["sp"], out["su"] = real(jump_speed(travel, game_time(snap), session), 1), "THOUSAND KM/S"
    out["br"], out["bx"], out["bc"] = ratio(boost.get("reserves")), int(bool(boost.get("engaged"))), int(bool(boost.get("critical")))
    out["hd"], out["vs"] = real(ins.get("heading"), 1), real(ins.get("vertical_speed_indicator"), 1)
    # Altitude above sea level is only sent near a planet; otherwise show the radar's height above ground.
    # With no ground in reach the game sends the biggest number a float can hold: "ar" 2, IN SPACE on the panel.
    radar = ins.get("altitude") is None
    height = float((ins.get("radar_altitude") if radar else ins["altitude"]) or 0)
    space = abs(height) > 1e30
    out["al"], out["ar"] = 0.0 if space else real(height, 1), 2 if space else int(radar and bool(veh))
    g = ins.get("g_meter") or {}
    out["g"], out["gp"] = real(g.get("current"), 2), real(g.get("max"), 2)
    if out["gp"] > 30:  # a crash or a jump gate: over 200 g was sent, which is no news about your flying
        out["gp"] = 0.0
    power = veh.get("power") or {}
    for key, name in (("h2", "hydrogen_fuel"), ("qf", "quantum_fuel")):
        # With the engines off the hydrogen reads empty, and so it does in what burns none.
        if ins.get(name) is not None and (key == "qf" or power.get("engines")) and (ins[name] or not kind(veh)):
            out[key] = ratio(ins[name])
    qt = veh.get("quantum_travel") or {}
    out["vt"] = deployed(fstate.get("vtol"))
    out["qs"] = tail(qt.get("state"), "QUANTUM_TRAVEL_STATE_")
    out["sl"], out["cl"] = ratio(qt.get("spool_ratio")), ratio(qt.get("calibration_ratio"))
    out["qd"] = plain((qt.get("destination") or {}).get("display_name")) or ("Destination set" if out["cl"] else "No destination")
    out["qw"] = quantum(veh, out.get("qf"), job)
    if out["qw"][0].startswith("AIM"):
        out["qd"] = "Pick it on the Starmap"
    out["sd"] = int(bool((veh.get("master_mode") or {}).get("spooled")))
    ground = ins.get("radar_altitude")
    out["ld"], out["rh"] = int(bool(fstate.get("is_landed"))), real(ground, 1) if ground is not None and abs(float(ground)) < 1e30 else 1e9
    if qt.get("eta_seconds") is not None:
        minutes, seconds = divmod(round(qt["eta_seconds"]), 60)
        out["qe"] = f"{minutes}:{seconds:02d}"

    # ship
    def calm(key, level):
        """The lights stay dark while all is well. In flight the game keeps several green, and WPN, SHLD and RADR amber."""
        flying = power.get("engines") and not fstate.get("is_landed")
        if key == "wpn":
            return level if level == RED and ready < len(guns) else OFF
        if key == "shld":
            if "shield_generators" not in had:
                return OFF
            off = flying and mode != "navigation" and not power.get("shield_generators")
            return level if level & 3 == RED else AMBER if off or mode != "navigation" and level == AMBER and ratio((veh.get("shields") or {}).get("level")) < 0.6 else OFF
        if key == "cool":  # the game never lights this one
            return AMBER if {"coolers", "life_support"} & set(missing) else OFF
        if key == "radr":
            return AMBER if "sensors" in missing else level if level & 3 == RED else OFF
        if key == "thr" and jumping:  # it reports a fault all through every jump
            return OFF
        return level if level & 3 > GREEN else OFF

    def annunciator(key):
        word = tail((veh.get("annunciators") or {}).get(key), "ANNUNCIATOR_STATE_")
        level = (GREEN if word == "nominal" else AMBER if word.startswith("minor") else
                 RED if word.startswith("major") else OFF)
        return level + (4 if word.endswith("flashing") else 0)

    doors = veh.get("doors") or {}
    is_open = tail(doors.get("open_state"), "DOOR_OPEN_STATE_") == "opened"
    is_locked = tail(doors.get("lock_state"), "DOOR_LOCK_STATE_") == "locked"
    guns = weapons.get("weapons") or []
    ready = sum(bool(w.get("ready_to_fire")) for w in guns)
    gear, vtol = deployed(fstate.get("gear")), deployed(fstate.get("vtol"))
    lights = int(bool(veh.get("lights_enabled")))
    had, memory = set(), (session or {}).get("memory")
    if session is not None and veh:
        name = veh.get("class_name") or ""
        had = session.setdefault("had", {}).setdefault(name, set(memory.get(name, "systems", []) if memory else ()))
    had |= {k for k in (*SYSTEMS, "shield_generators") if power.get(k)}  # some vehicles have no life support or shields: no fault
    if memory and had:
        memory.put(name, "systems", sorted(had))
    missing = [k for k in SYSTEMS if k in had and power.get("engines") and not power.get(k)]
    out["of"] = [SYSTEMS[k] for k in missing]
    out["an"] = [calm(k, annunciator(k)) for k in ANN_KEYS]
    if "life_support" in missing:
        out["l5"] = "LIFE"  # borrows the light of the coolers
    # RSI sends the faces as front, back, left, right. The panel draws them clockwise from the front.
    faces = [ratio(f) for f in ((veh.get("shields") or {}).get("faces") or [])[:6]]
    if len(faces) == 1:  # one bubble all around: drawn as four, or a half empty ring looks like an open stern
        faces *= 4
    out["sf"] = [faces[i] for i in (0, 3, 1, 2)] if len(faces) == 4 else [real(f) for f in faces]
    if veh.get("health") is not None:  # not sent is not the same as destroyed
        out["hu"] = ratio(veh["health"])
    out["gu"] = f"{ready}/{len(guns)}" if guns else "-"
    out["gl"] = gun_groups(guns, job)
    # What the ship is set to fire, over the gun list. The game does not send missiles left, armed or locked.
    if job == "missile":
        out["bn"] = ["GUNS OFF", "Missile mode. Tap Guns to go back."]
    elif job in GUNS_OFF:
        out["bn"] = ["GUNS OFF", f"{job.capitalize()} mode. Tap Guns to fight."]
    out["so"], out["pw"] = int(bool(power.get("shield_generators"))), int(bool(power.get("powerplants")))
    out["gr"] = int(bool(kind(veh)))
    if job == "salvage" and tools:  # two more salvage buttons beside the ship; ships with two jobs have no room for Modifier in the column
        out["sb"] = 1 if any(b["action"] == "v_salvage_cycle_modifiers_focused" for b in tools) else 2
    out["sv"] = ratio((veh.get("shields") or {}).get("level"))
    for c in weapons.get("countermeasures") or []:
        key = {"decoy": "cd", "noise": "cn"}.get(tail(c.get("type"), "COUNTERMEASURE_TYPE_"))
        if key:
            out[key] = str(c.get("amount", 0))
    # Parts of the ship drawing: engines, lights, guns (0 off, 1 powered, 2 ready to fire), doors, gear.
    out["sx"] = [int(bool(power.get("engines"))), lights, 2 if ready else int(any(w.get("is_powered") for w in guns)),
                 int(is_open), gear]

    if tools and (job in (*WORK, "scanning") or model(veh.get("class_name") or "") in buttons["tools"]["cargo"]["ships"]):  # at work: how high, how fast and how much fuel, in the Ship page's corners
        fuel = out.get("h2") if power.get("engines") else None  # engines off: the tank reads empty
        ground = float(ins.get("radar_altitude") or 0)  # not the altitude above sea level: this is what you can fly into
        high = height if (above := ground < 1e30) is False else ground
        near = annunciator("prox") & 3
        rate = abs(float(ins.get("speed") or 0))
        out["cr"] = [["ABOVE GROUND" if above else "ALTITUDE", "SPACE" if abs(high) > 1e30 else f"{high / 1000:.0f} km" if abs(high) >= 10000 else f"{high:.0f} m", near if near > 1 else OFF],
                     ["SPEED M/S", f"{rate:.1f}" if rate < 10 else f"{rate:.0f}", OFF],
                     ["HYDROGEN", "-" if fuel is None else f"{100 * fuel:.0f}%", OFF if fuel is None else RED if fuel < 0.1 else AMBER if fuel < 0.25 else OFF]]
        if kind(veh):  # no hydrogen in those
            out["cr"].pop()

    # pilot
    def gauge(key):
        v = vit.get(key) or {}
        cur, top = float(v.get("current") or 0), float(v.get("max") or 0)
        # Oxygen comes as 0..1, the rest as 0..100.
        # The game's own mobiGlas cuts the decimals off: 51.96 is 51 there.
        return [ratio(cur / top), str(int((100 * cur / top if top <= 1 else cur) + 0.001))] if top else [0, "-"]

    out["pn"] = plain(astate.get("player_name")) or "PILOT"
    out["hr"] = real(vit.get("heart_rate"), 1)
    out["hp"], out["o2"], out["fo"], out["dr"] = (gauge(k) for k in ("health", "oxygen", "hunger", "thirst"))
    if actor and snap.get("down"):
        since, dead = snap["down"]
        minutes, seconds = divmod(max(0, int(time.time() - since)), 60)
        out["dn"] = "DEAD" if dead else f"DOWNED   {minutes}:{seconds:02d}"
    contract = (astate.get("tracked_contract") or {}).get("details") or {}
    if contract.get("title"):
        done, total = int(contract.get("objectives_completed") or 0), int(contract.get("objectives_total") or 0)
        out["ct"], out["cp"] = plain(contract["title"]), [done, total]
        out["co"] = re.sub(r":?\s*%\w+", "", plain((contract.get("current_objective") or {}).get("text")))  # "Waves Defeated: %ls" was sent
        out["cg"] = f"{plain(contract.get('giver_name'))}   {done} of {total} objectives done".strip()
        if contract.get("ends_at_unix_ms"):
            out["ce"] = max(0, round(int(contract["ends_at_unix_ms"]) / 1000 - time.time()))
    if actor:
        temp, rad = env.get("external_temperature"), float(env.get("ambient_radiation_rate") or 0)
        crime, air = int(astate.get("crime_stat") or 0), bool(env.get("breathable_atmosphere"))
        # Helmet: 0 not sure, 1 on, 2 off with air to breathe, 3 off without
        out["he"] = {"on": 1, "off": 2 if air else 3}.get(snap.get("helmet"), 0)
        cold_or_hot = temp is not None and not -20 <= float(temp) <= 45
        out["en"] = [["OUTSIDE", num(temp, 0, "\u00b0C"), AMBER if cold_or_hot else OFF],
                     ["AIR", "OK" if air else "NONE", GREEN if air else AMBER],
                     ["PRESSURE", num(vit.get("pressure"), 2), OFF],
                     ["GRAVITY", num(vit.get("gravity"), 2, " g"), OFF],
                     ["RADIATION", num(rad, 1), RED if rad > 1 else OFF],
                     ["CRIMESTAT", str(crime), RED if crime >= 3 else AMBER if crime else OFF]]
    happened = [(e["t"] / 1000, tail(e["type"], "ACTOR_")) for e in snap["events"][:5]] + list((money or {}).get("lines", ()))
    out["ev"] = [time.strftime("%H:%M:%S   ", time.localtime(at)) + plain(text) for at, text in sorted(happened, key=lambda e: -e[0])[:5]]
    if (last := (money or {}).get("finished")) and (1.5 if last["paid"] else 7) < snap["server_time"] - last["at"] < 20:  # by then it has paid
        out["cf"] = [last["at"], (f"+{last['paid']:,} aUEC   " if last["paid"] else "No payout seen   ") + plain(last["title"]), last["paid"]]
    if boom := snap.get("boom"):  # [seconds since you started it, how long this ship takes or 0 if not known yet]
        since, takes = int(snap["server_time"] - boom[0]), int(snap.get("fuse") or 0)
        out["sdn"] = [since, takes] if seat_of(st) == (boom[1] or "?") else None
        out["sdt"] = [f"SELF DESTRUCT  {max(0, takes - since) if takes else since}{'' if takes else ' s ago'}",
                      "Unless you stopped it with a key" if out["sdn"] else "Get away from the ship", RED + 4]
    elif snap.get("boom_off") and snap["server_time"] - snap["boom_off"] < 10:
        out["sdt"] = ["SELF DESTRUCT STOPPED?", "Check the game's own countdown", AMBER]

    # button lights
    def on(key):
        s = settings.get(key) or {}
        return int(bool(s.get("enabled") and s.get("active")))

    aim = weapons.get("settings") or {}
    lamps = {
        "guns": int(job == "combat"), "gimbal_lock": int(bool(aim.get("gimbals_locked"))),
        "stagger": int(bool(aim.get("staggered_fire"))),
        "night": int(bool((st.get("turret") or {}).get("light_amplification"))), "helmet": out.get("he", 0),
        "mining": int(job == "mining"), "salvaging": int(job == "salvage"), "refuelling": int(job == "refuel"),
        "wings": deployed(fstate.get("transformation")), "scanning": int(job == "scanning"),
        "flying": int(job not in (*WORK, "scanning")),
        "gear": gear, "vtol": vtol, "lights": lights, "doors": AMBER if is_open else OFF, "doors_open": int(is_open),
        "locks": int(is_locked), "nav": int(mode == "navigation"),
        "quantum": AMBER if out["qs"] == "aligning" else int(out["qs"] == "traveling"),
        "power": int(bool(power.get("powerplants"))), "engines": int(bool(power.get("engines"))),
        "shields": int(bool(power.get("shield_generators"))), "weapons": int(bool(power.get("weapons"))),
        "gsafe": on("ifcs_g_safe"), "limiter": on("ifcs_speed_limiter"), "esp": on("ifcs_esp"),
        "gravcomp": on("ifcs_gravity_compensation"), "coupled": on("ifcs_coupled"), "cruise": on("ifcs_cruise_mode"),
        "proximity": on("ifcs_proximity_assist"), "stability": on("ifcs_stability"),
    } if veh else {}
    if lamps and session is not None and session.get("engines_out"):  # the button that helps lights up red
        lamps["engines" if out["pw"] else "power"] = RED
    out["ql"] = [lamps.get(b.get("lamp"), 0) for b in buttons["flight"]]
    out["wl"] = [lamps.get(b.get("lamp"), 0) for b in buttons["ship"]]
    out["tl"] = [lamps.get(b.get("lamp"), 0) for b in tools]
    if view:
        out["tb"] = [[page, name, ICONS[icon]] for page, name, icon in view["tabs"]]
        out["go"], out["ro"] = view["go"], view["role"].upper()
        out["gn"] = int(view["place"] in ("gunner", "crew"))
        out["kl"], out["jl"] = ([lamps.get(b.get("lamp"), 0) for b in (extra or {}).get(k, ())] for k in ("combat", "job"))
    return out


def warn(values: dict, callouts: Callouts, session: dict | None = None) -> None:
    """Adds the warning to show, if any."""
    if session is not None:  # only firmware that knows a red button still switches it on with one tap
        session["engines_out"] = bool(session.get("units")) and (callouts.banner or [""])[0] in ("ENGINES OUT", "NO ENGINES", "NO POWER")
    if callouts.banner:
        values["wa"] = callouts.banner
        if callouts.banner[0] in ("ENGINES OUT", "NO ENGINES", "NO POWER"):  # the game leaves these lights dark
            for i in (0, 2, 3) if "POWER" in callouts.banner[1].upper() else (2,):
                values["an"][i] = RED
    if line := values.pop("sdt", None):  # while you run for the door, or when the big page is put away
        first, _, level = (callouts.banner or ["", "", OFF])[:3]
        if not (first.startswith(("MISSILE", "LOCK ON YOU")) or line[2] == AMBER and level & 3 == RED):
            values["wa"] = line


@functools.lru_cache(maxsize=64)
def find_ship(class_name: str) -> str:
    """The picture for the game's ship name. Variants share one: drak_cutlass_black_pirate -> drak_cutlass_black."""
    index = ship_index()
    words = class_name.lower().split("_")
    if class_name.lower() in index:
        return class_name.lower()
    best, score = "generic", 0.0
    for name in index:
        theirs = name.split("_")
        if EXTENDED in name:
            continue
        if len(words) < 2 or theirs[:2] != words[:2]:  # same maker and same model
            continue
        same = len(set(words) & set(theirs))
        rank = same - 0.1 * len(set(theirs) - set(words)) + 0.001
        if rank > score:
            best, score = name, rank
    return best


def with_spindles(snap: dict, memory) -> dict:
    """The Hull ships never say where their spindles are (seen in the game on a B and a C), so go by the last thing the panel
    asked for. It is kept for that one ship, by the number in its seat's name: a newly delivered one has them in. A Hull C can
    only land with them in."""
    ship = (snap["state"].get("vehicle") or {}).get("state") or {}
    flight = ship.get("flight") or {}
    name = (ship.get("class_name") or "").lower()
    if not name.startswith("misc_hull_") or (flight.get("state") or {}).get("transformation") is not None:
        return snap
    if model(name) == "misc_hull_c" and flight.get("state", {}).get("is_landed"):
        memory.put(name, "spindles_out", None)
    out = memory.get(name, "spindles_out") == seat_of(snap["state"])
    flight = {**flight, "state": {**(flight.get("state") or {}), "transformation": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_" + ("DEPLOYED" if out else "RETRACTED")}}
    return {**snap, "state": {**snap["state"], "vehicle": {**snap["state"]["vehicle"], "state": {**ship, "flight": flight}}}}


def seat_of(state: dict) -> str:
    return ((state.get("actor") or {}).get("state") or {}).get("seat_name") or "?"


def picture(ship: dict, shown: str) -> str:
    """The picture for the ship as it is now: a Hull A, B or C with its spindles out has its own. While they move the panel
    keeps what it shows. An empty name means you are in no ship, and changes nothing either."""
    if not ship.get("class_name"):
        return shown
    name = find_ship(ship["class_name"])
    if name + EXTENDED not in ship_index():
        return name
    spindles = tail(((ship.get("flight") or {}).get("state") or {}).get("transformation"), "VEHICLE_COMPONENT_DEPLOYMENT_STATE_")
    if spindles in ("deploying", "retracting") and shown.removesuffix(EXTENDED) == name:
        return shown
    return name + EXTENDED if spindles == "deployed" else name


@functools.lru_cache(maxsize=1)
def ship_index() -> dict[str, list]:
    try:
        return json.loads((SHIPS / "index.json").read_text())
    except (OSError, ValueError):
        return {}  # pictures not made yet: see tools/get_ships.py


def ship_messages(name: str, pieces: list[int] | None = None, idle: bool = False) -> list[dict]:
    """The packed picture in numbered pieces: all of them, or just the ones the panel says it missed."""
    try:
        data = (SHIPS / f"{name}.z").read_bytes()
    except OSError:
        return []
    count = -(-len(data) // PIECE)
    return ([] if pieces else [{"t": "i0", "n": len(data), "idle": idle}]) + [
        {"t": "i", "k": k, "d": base64.b64encode(data[k * PIECE:(k + 1) * PIECE]).decode()} for k in pieces or range(count)
    ] + [{"t": "i1", "n": len(data), "b": ship_index().get(name, [])}]


def group_of(action: dict) -> str:
    """The game files its two tractor beam actions under salvage, where a cargo ship would never show them."""
    return "vehicle_tractor" if action["action_name"].startswith("tractor_beam_vehicle") else action.get("category") or "other"


def button_messages(pages: dict[str, list[dict]], actions: list[dict]) -> list[dict]:
    known = {a["action_name"]: a for a in actions}
    # "confirm": true in buttons.json asks for a second tap, like Eject
    return [{"t": "q", "p": page[0], "l": [[b["action"], b["label"],
                                            flags(known.get(b["action"], {"action_name": b["action"]}))
                                            | (2 if b.get("confirm") else 0) | (0 if b.get("lamp") else 8),
                                            ICONS.get(b.get("icon"), "")] for b in rows]}
            for page, rows in pages.items()]


def action_messages(actions: list[dict], wanted=None) -> list[dict]:
    """The button list, one message per 30 buttons so no line gets too long for the panel.
    `wanted` says which categories can be used now; without it, all are sent."""
    order = list(CATEGORIES)
    groups: dict[str, list] = {}
    for a in actions:
        if wanted is None or wanted(group_of(a)):
            groups.setdefault(group_of(a), []).append(a)
    out = [{"t": "a0"}]
    for cat in sorted(groups, key=lambda c: order.index(c) if c in order else 99):
        name, icon = CATEGORIES.get(cat) or (cat.removeprefix("spaceship_").replace("_", " ").capitalize(), "tune")
        rows = [[a["action_name"], human(a["action_name"]), flags(a)] for a in groups[cat]]
        out += [{"t": "a", "c": name, "i": ICONS[icon], "l": rows[i:i + 30]} for i in range(0, len(rows), 30)]
    return out + [{"t": "a1"}]


# ---------- voice commands ----------
VOICE_PAGES = {"flight": FLIGHT, "ship": SHIP, "pilot": PILOT, "combat": COMBAT, "all": ALL}
VOICE_MODES = {"guns": "COMBAT", "missile": "MISSILE", "quantum": "QUANTUM_NAVIGATION"}  # to the names in bridge.MODES


def voice_commands(buttons: dict, actions: list[dict]) -> list[dict]:
    """The commands in buttons.json that work now. Eject, self destruct, emergency exit and jettison are left out
    whatever the file says: a misheard word must never do those."""
    known = {a["action_name"] for a in actions}
    return [c for c in buttons.get("voice") or [] if c.get("page") in VOICE_PAGES or c.get("mode") in VOICE_MODES
            or (c.get("action") in known and not DANGER.search(c["action"]))]


def not_now(action: str, state: dict) -> str:
    """Why a spoken command must wait, or "". The game's only quantum action also stops a jump, so by voice it may only start one."""
    if action != "v_toggle_qdrive_engagement":
        return ""
    ship = (state.get("vehicle") or {}).get("state") or {}
    master = ship.get("master_mode") or {}
    drive = tail((ship.get("quantum_travel") or {}).get("state"), "QUANTUM_TRAVEL_STATE_")
    if tail(master.get("mode"), "VEHICLE_MASTER_MODE_") != "navigation":
        return "switch to NAV first"
    if drive in ("aligning", "traveling"):
        return "already jumping"
    if drive == "cooldown":
        return "the drive is cooling down"
    return "" if master.get("spooled") else "still spooling"


def money_message(earnings) -> dict:
    """The page behind the money card: totals, where it came from, and the last changes."""
    now, some = earnings.summary(), earnings.details()
    show = lambda n: "-" if n is None else f"{n:,}"  # noqa: E731
    hours, minutes = divmod(int(now["played"] // 60), 60)
    names = {"contract": "Contracts", "award": "Awards", "other": "Other income"}
    return {"t": "mny", "s": [["EARNED", show(now["earned"])], ["PER HOUR", show(now["per_hour"])], ["SPENT", show(now["spent"])],
                              ["PER HOUR AFTER COSTS", show(now["net_per_hour"])]],
            "p": f"{hours} h {minutes:02d} min played" if hours else f"{minutes} min played",
            "k": [[label, some["sums"][key][0], show(some["sums"][key][1])] for key, label in names.items()],
            "l": [[time.strftime("%H:%M", time.localtime(at)), plain(what) + (f"   {times} times" if times > 1 else ""), f"{change:+,}", int(change > 0)]
                  for at, what, change, times in some["rows"]]}


def spots_messages(spots, opens: int) -> list[dict]:
    """The page with the places you saved. `opens`: 1 shows it, 2 closes it if it came up by itself, 3 closes it, 0 leaves it."""
    def when(spot):
        return time.strftime("%b %d %H:%M", time.localtime(spot["at"]))
    here = spots.here
    rows = [[s["id"], plain(s["name"]), plain(spots.place(s)), when(s), plain(spots.away(s)), *(f"{n / 1000:,.1f} km" for n in s["xyz"])] for s in spots.list]
    return ([{"t": "sp0", "h": [plain(spots.place(here)), when(here)] if here else [], "g": spots.target}]
            + [{"t": "sp", "l": rows[i:i + 8]} for i in range(0, len(rows), 8)] + [{"t": "sp1", "o": opens}])


# The panel turns letters into sounds by rule and gets these wrong. Spelled like this it hears them.
SOUNDS_LIKE = {"A T C": "EIGHTY SEE", "V TOL": "VEE TALL", "A": "UH", "AREA": "AIRY UH", "LIMITER": "LIMIT ER", "DECOUPLED": "DEE COUPLED",
               "MINING": "MY NING", "SAY HI": "SEY HIGH"}


def as_heard(say: str) -> str:
    say = re.sub(r"[^A-Z ]", "", plain(say).upper())
    for word, sounds in SOUNDS_LIKE.items():
        say = re.sub(rf"\b{word}\b", sounds, say)
    return say


def voice_messages(commands: list[dict], words: bool = False) -> list[dict]:
    """Every phrase with its command's number; the panel answers with the number it heard. The iPad app gets them as normal `words`."""
    rows = [[i, plain(say) if words else as_heard(say)] for i, c in enumerate(commands) for say in c["say"]]
    listed = "\n".join(plain(" / ".join(c["say"])) for c in commands)
    return ([{"t": "v0"}] + [{"t": "v", "l": rows[i:i + 40]} for i in range(0, len(rows), 40)] + [{"t": "v1", "l": listed}])


MODE_BUTTONS = {"v_set_flight_mode": ("FLIGHT", "COMBAT"), "v_set_guns_mode": ("COMBAT",), "v_set_mining_mode": ("MINING",),
                "v_set_salvage_mode": ("SALVAGE",), "v_set_refuel_mode": ("REFUEL",), "v_set_scan_mode": ("SCANNING",)}


class SerialPanel:
    """Feeds one panel and passes its button presses to the game. The USB cable comes first; Wi-Fi is used while there
    is no cable, if the panel knows your network and was connected by cable once."""

    pause = 0.02  # between the pieces of a picture

    def __init__(self, hub, port: str, rate: float, memory: Memory | None = None):
        self.watching: asyncio.Task | None = None  # whether the last mode button did anything
        self.hub, self.want, self.rate = hub, port, rate
        self.buttons, self.memory = load_buttons(), memory or Memory(None if hub.mock or port == "off" else MEMORY)
        self.session: dict = {"memory": self.memory}
        self.link: UsbLink | WifiLink | None = None
        self.ready = self.reading = False
        self.afresh = False  # the panel has just started: send it everything again
        self.key = panel_link.shared_key()
        self.deaf: dict[str, float] = {}  # ports where nothing answered, and until when to leave them alone
        self.callouts, self.can_talk = Callouts(), False  # sounds and voice commands came with firmware 0.5
        self.words = False  # the iPad app: it has its own speech recognition
        self.voice: list[dict] = []
        self.sent_actions: list | None = None
        self.sent_tools: list | None = None
        self.tabs, self.has_tabs = Tabs(self.memory), False  # firmware before 0.4 has four fixed tabs
        self.sent_extra: dict = {}
        self.sent_groups: set | None = None
        self.sent_ship: str | None = None
        self.idle_ship, self.idling = "", False
        self.painting: asyncio.Task | None = None  # a picture on its way
        self.ship_due = 0.0  # when to stop waiting for the panel to confirm the picture
        self.shown_tabs: set[int] = set()
        self.sent_money: tuple | None = None
        self.led = hub.spots.target
        self.can_mark, self.sent_spots = False, 0  # saved spots came with firmware 0.7
        self.spots_told, self.spots_saved = hub.spots.told, hub.spots.saved
        self.last_ship = self.last_name = ""
        self.aboard = self.wrecked = 0.0
        self.game_clock, self.ticked = None, time.monotonic()  # the clock in the last frame, and when it last moved
        self.played, self.was_live = time.monotonic(), False  # when there was last something to show
        self.lock = threading.Lock()  # pyserial breaks if two threads write at once

    def write(self, *messages: dict) -> None:
        data = b"".join(json.dumps(m, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
                        for m in messages)
        with self.lock:
            self.link.write(data)

    def reader(self, link, loop, lines: asyncio.Queue) -> None:
        buf = b""
        try:
            while self.reading:
                buf += link.read()
                *done, buf = buf.split(b"\n")
                for line in done:
                    if line.startswith(b">{"):
                        loop.call_soon_threadsafe(lines.put_nowait, line[1:])
        except OSError as err:  # pyserial's errors are OSErrors too
            if self.reading and link.kind == "Wi-Fi":
                print(f"[panel] Wi-Fi: {err}", flush=True)
        if self.reading:
            loop.call_soon_threadsafe(lines.put_nowait, None)  # the cable was pulled, or the connection was lost

    async def on_line(self, raw: bytes) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        if msg.get("t") == "hello" and msg.get("dev") == "sc-panel":
            print(f"[panel] {self.link.kind} {self.link.name}: firmware {msg.get('fw')}, touch "
                  f"{'ok' if msg.get('touch') else 'NOT FOUND'} {msg.get('err') or ''}".rstrip(), flush=True)
            version = tuple(int(n) for n in re.findall(r"\d+", msg.get("fw") or "0")[:3])
            self.has_tabs, self.can_talk, self.can_mark = version >= (0, 4), version >= (0, 5), version >= (0, 7)
            self.session["units"] = version >= (0, 5, 3)
            self.words = bool(msg.get("say"))
            if msg.get("ip"):
                panel_link.remember_address(str(msg["ip"]))
            if self.can_talk and self.link.kind == "USB" and msg.get("kid") != panel_link.key_id(self.key):
                if not self.ready:  # it answers with another hello, which has the new key's name
                    print("[panel] pairing it with this PC, for use over Wi-Fi", flush=True)
                    await asyncio.to_thread(self.write, {"t": "pair", "k": self.key.hex()})
            self.ready = self.afresh = True
            if msg.get("fw") == "0.5.1":  # its Sleep holds the powered screen in reset, which left one with a ghost image
                print("[panel] WARNING: do not use Sleep on this panel, it can damage the screen. Flash it again: docs/FLASHING.md", flush=True)
                await asyncio.to_thread(self.write, {"t": "r", "ok": False, "m": "Do not use Sleep: update this panel"})
        elif msg.get("t") == "ship":
            self.ship_due = 0.0
            if not msg.get("ok"):
                miss = [int(k) for k in msg.get("miss") or []]
                print(f"[panel] resending {len(miss) or 'all'} pieces of the ship picture", flush=True)
                self.ship_due = time.time() + 5
                self.paint(ship_messages(self.sent_ship or self.idle_ship or "generic", miss))
        elif msg.get("t") == "bounce" and self.idling:  # the idle page flies a random ship, another one at every wall
            names = [n for n in ship_index() if n not in ("generic", self.idle_ship)]
            if names:
                self.idle_ship, self.sent_ship = random.choice(names), None  # the panel unpacks it over the picture of your ship
                self.paint(ship_messages(self.idle_ship, idle=True))
        elif msg.get("t") == "perf":
            print(f"[panel] {msg['fps']} frames/s, {msg['draw_ms']} ms to draw each, {msg['heap']} bytes free", flush=True)
        elif msg.get("t") == "said" and self.ready:
            self.saying = asyncio.create_task(self.said(msg))  # changing mode takes a moment, and buttons must work meanwhile
        elif msg.get("t") == "stray":  # a touch it ignored because the page had just changed by itself
            print(f"[panel] ignored a touch on {msg.get('a')}, meant for the page before", flush=True)
        elif msg.get("t") == "tab":  # you picked a page yourself
            self.tabs.picked(int(msg.get("n", -1)))
        elif msg.get("t") == "press" and self.ready:
            name = str(msg.get("a", ""))
            if name == "@money":  # start counting from here
                self.hub.earnings.reset(time.time())
                return
            if name == "@role":  # the corner button: who the tabs are for. Not a game action.
                role = self.tabs.cycle_role()
                print(f"[panel] tabs for: {role}", flush=True)
                note = {"auto": "Tabs follow your seat", "everything": "Showing every tab"}.get(role, f"Tabs for a {role}")
                await asyncio.to_thread(self.write, {"t": "r", "ok": True, "m": note})
                return
            if name.startswith("@spot"):  # not a game action either
                ok, note = self.spot(name[5:])
                await asyncio.to_thread(self.write, {"t": "r", "ok": ok, "m": plain(note)})
                return
            if name.startswith("v_set_"):
                self.tabs.tapped = time.monotonic()
            elif name.startswith("v_operator_mode_cycle"):
                self.tabs.cycled = time.monotonic()
            name = self.spindles(name)
            result = await self.hub.trigger(name, msg.get("h") or None)
            ok = result["status"] == "OK"
            self.moved(name, ok)
            print(f"[panel] {name} -> {result['status']}", flush=True)
            text = human(name) if ok else f"{human(name)}: {result['status'].replace('_', ' ').lower()}"
            await asyncio.to_thread(self.write, {"t": "r", "ok": ok, "m": plain(text)})
            if name.startswith(("v_set_", "v_operator_mode_cycle")):  # a newer mode button makes the last one's outcome uninteresting
                if self.watching:
                    self.watching.cancel()
                self.watching = asyncio.create_task(self.changed(MODE_BUTTONS[name])) if ok and name in MODE_BUTTONS else None

    def spots(self) -> list[dict]:
        """The list again, and whether its page comes up: when you typed the command, not when the panel was just plugged in."""
        spots = self.hub.spots
        told, saved = spots.told != self.spots_told and time.time() - spots.here["at"] < 10, spots.saved != self.spots_saved
        led, self.led = spots.target != self.led and spots.target >= 0, spots.target
        self.sent_spots, self.spots_told, self.spots_saved = spots.version, spots.told, spots.saved
        if told and (guide := spots.guide()):  # on the way somewhere: the new distance, not the page
            return spots_messages(spots, 0) + [{"t": "r", "ok": True, "m": plain(f"{guide['name']}: {guide['way']}")}]
        return spots_messages(spots, 1 if told else 3 if led else 2 if saved else 0)

    def spot(self, what: str) -> tuple[bool, str]:
        """"+Cave" saves the place you are at, "=3:Cave" renames spot 3, "-3" deletes it, ">3" leads you back to it or stops."""
        spots, number = self.hub.spots, int(match[0]) if (match := re.match(r"\d{1,6}", what[1:])) else -1
        if what[:1] == "+":
            spot = spots.save(what[1:])
            return bool(spot), (f"Saved: {spot['name']}" if spot else "The list is full. Delete a spot first." if len(spots.list) >= MOST_SPOTS
                                else "Type /showlocation again first" if spots.here else "Type /showlocation in chat first")
        if what[:1] == "=":
            return (True, "Renamed") if spots.rename(number, what.partition(":")[2]) else (False, "That name does not work")
        if what[:1] == ">" and spots.find(number):
            spot = spots.lead(number)
            return True, f"Guiding you to {spot['name']}" if spot else "Guiding stopped"
        return (True, "Deleted") if what[:1] == "-" and spots.remove(number) else (False, "That spot is gone")

    def spindles(self, name: str) -> str:
        """On a ship that does not say where its spindles are, send out or in, never "the other way": then the panel knows."""
        ship = (self.hub.state.get("vehicle") or {}).get("state") or {}
        known = with_spindles({"state": self.hub.state}, self.memory)["state"]
        if name != "v_transform_cycle" or known is self.hub.state:
            return name
        out = self.memory.get(ship["class_name"], "spindles_out") == seat_of(known)
        return "v_transform_retract" if out else "v_transform_deploy"

    def moved(self, name: str, ok: bool) -> None:
        ship = ((self.hub.state.get("vehicle") or {}).get("state") or {}).get("class_name") or ""
        if ok and name in ("v_transform_deploy", "v_transform_retract") and ship.lower().startswith("misc_hull_"):
            self.memory.put(ship, "spindles_out", seat_of(self.hub.state) if name == "v_transform_deploy" else None)

    def paint(self, messages: list[dict]) -> None:
        """Send a picture bit by bit. In one go it keeps the panel busy for half a second, and a tap in that time was lost."""
        async def send() -> None:
            for m in messages:
                await asyncio.to_thread(self.write, m)
                await asyncio.sleep(self.pause)
        if self.painting:
            self.painting.cancel()
        self.painting = asyncio.create_task(send())
        self.painting.add_done_callback(lambda t: t.cancelled() or t.exception())  # the cable was pulled: the next hello starts afresh

    def fuse(self, snap: dict) -> None:
        """How long this ship's self-destruct takes. The game does not say (they run 10 to 80 s), so it is timed the first time
        a ship blows up that way, and only then can the panel count down instead of up."""
        boom, ship = self.hub.boom, (snap["state"].get("vehicle") or {}).get("state") or {}
        if ship.get("class_name"):
            self.last_ship, self.last_name, self.aboard = ship["class_name"], plain(ship.get("name")), snap["server_time"]
        for when, vehicle, _ in self.hub.contracts.wrecks[-3:]:
            if self.last_ship and vehicle == self.last_ship and -5 < when - self.aboard < 300 and when > self.wrecked + 1:
                self.wrecked = when
                if not any(e["what"] == "lost" and e["at"] == when for e in self.hub.contracts.events):  # another screen may have said so
                    self.hub.contracts.events.append({"at": when, "what": "lost", "title": self.last_name})
        if not boom:
            return
        for when, vehicle, reason in self.hub.contracts.wrecks[-3:]:
            if reason == "SelfDestruct" and when > boom[0] and vehicle == self.last_ship:
                self.memory.put(self.last_ship, "fuse", round(when - boom[0]))
                self.hub.boom = snap["boom"] = None
                return
        snap["fuse"] = self.memory.get(self.last_ship, "fuse", 0)
        if snap["server_time"] - boom[0] > (snap["fuse"] or 85) + 10:  # it was stopped with a key, or you left the ship for good
            self.hub.boom = snap["boom"] = None

    async def changed(self, wanted: tuple) -> None:
        """The game answers OK to a mode button even when nothing happens, so look, and say so. It never presses again."""
        for _ in range(12):
            await asyncio.sleep(0.1)
            if self.hub.operator_mode().replace("ACTOR_OPERATOR_MODE_", "") in ("", *wanted):
                return
        await asyncio.to_thread(self.write, {"t": "r", "ok": False, "m": "The ship did not change mode. Try again."})

    async def said(self, msg: dict) -> None:
        """The panel recognised one of the voice commands."""
        k, sure = int(msg.get("id", -1)), msg.get("p", 0)
        if not 0 <= k < len(self.voice):
            print("[panel] voice: heard \"Computer\", then nothing it knows", flush=True)
            return
        command = self.voice[k]
        if command.get("page"):
            page = VOICE_PAGES[command["page"]]
            ok = page in self.shown_tabs
            status = "OK" if ok else "that tab is not there now"
            if ok:
                await asyncio.to_thread(self.write, {"t": "page", "n": page})
        elif command.get("mode"):
            if self.watching:
                self.watching.cancel()
            status = await self.hub.to_mode(VOICE_MODES[command["mode"]])
            ok = status == "OK"
        else:
            status = not_now(command["action"], self.hub.state) or (await self.hub.trigger(command["action"], None))["status"]
            ok = status == "OK"
            self.moved(command["action"], ok)
        print(f"[panel] voice: {command['say'][0]} ({sure}) -> {status}", flush=True)
        text = command["say"][0].capitalize() + ("" if ok else f": {status.replace('_', ' ').lower() if status.isupper() else status}")
        await asyncio.to_thread(self.write, {"t": "r", "ok": ok, "m": plain(text)}, *([] if ok else [{"t": "snd", "n": "unable"}]))

    def resting(self, snap: dict) -> str:
        """Why there has been nothing to show for a while, or ""."""
        live, now = snap["link"]["status"] == "live", time.monotonic()
        if (clock := (snap.get("header") or {}).get("game_time_unix_ms")) is None or clock != self.game_clock:
            self.game_clock, self.ticked = clock, now
        frozen = now - self.ticked > FROZEN  # a game that hangs keeps the connection, and its last picture must not stay up
        if live and not frozen and (snap["mock"] or snap["state"].get("actor") or snap["state"].get("vehicle")):
            self.played = now
        if not live and self.was_live:  # the game was just closed
            self.played = max(self.played, now)
        self.was_live = live
        if now - self.played < (MENU_AFTER if live else IDLE_AFTER):
            return ""
        return "Star Citizen has stopped responding" if live and frozen else "At the game's main menu" if live else "Star Citizen is not running, or telemetry is off"

    async def feed(self) -> None:
        asked = asked_idle = 0.0
        while True:
            await asyncio.sleep(1 / self.rate)
            if not self.ready:
                if time.time() - asked > 1:
                    asked = time.time()
                    await asyncio.to_thread(self.write, {"t": "hi"})
                continue
            if self.afresh:  # here and not when it says hello, which can be halfway through the lines below
                self.afresh = False
                self.sent_actions = self.sent_tools = self.sent_groups = self.sent_ship = self.sent_money = None
                self.sent_spots = 0
                self.sent_extra = {}
            snap = with_spindles(self.hub.snapshot(), self.memory)
            self.fuse(snap)
            resting = self.resting(snap)
            self.idling = bool(resting)
            if resting:  # no frames: the panel shows its moving stars and dims, never a still page
                if time.monotonic() - asked_idle > (1 if self.session.get("units") else 10):
                    asked_idle = time.monotonic()  # firmware before 0.5.3 only knows "Lost the bridge": say now and then what it is
                    await asyncio.to_thread(self.write, {"t": "idle", "m": resting} if self.session.get("units") else {"t": "r", "ok": True, "m": resting})
                continue
            jobs = ship_jobs(snap, self.buttons, self.session)
            view = {**self.tabs.update(snap["state"], jobs=jobs), "role": self.tabs.role} if self.has_tabs else None
            if self.sent_actions is not self.hub.actions:
                self.sent_actions = self.hub.actions
                self.sent_tools, self.sent_extra, self.sent_groups = None, {}, None  # they carry each action's flags too
                if self.can_talk and (self.link.kind != "Screen" or self.words):  # a browser has no voice commands
                    self.voice = voice_commands(self.buttons, self.sent_actions)
                    await asyncio.to_thread(self.write, *voice_messages(self.voice, self.words))
            every = {group_of(a) for a in self.sent_actions or ()}
            groups = {c for c in every if not view or self.tabs.allowed(view, c, jobs)}
            if groups != self.sent_groups:
                self.sent_groups = groups
                await asyncio.to_thread(self.write, *action_messages(self.sent_actions or [], groups.__contains__))
            fitted = fit(snap, self.buttons, self.session)
            extra = {"combat": fitted[view["fight"]], "job": fitted["scan"] if any(t[0] == JOB for t in view["tabs"]) else []} if view else {}
            seated = view and view["place"] == "pilot"
            changed = {k: rows for k, rows in {"flight": fitted["flight"], "ship": fitted["ship"], "pilot": (fitted if seated else self.buttons)["pilot"], **extra}.items() if rows and rows != self.sent_extra.get(k)}
            if changed:
                self.sent_extra.update(changed)
                await asyncio.to_thread(self.write, *button_messages(changed, self.sent_actions or []))
            tools = pick_tools(snap, fitted, self.session)
            if tools != self.sent_tools:
                self.sent_tools = tools
                (message,) = button_messages({"tools": tools}, self.sent_actions)
                await asyncio.to_thread(self.write, {**message, "m": self.session.get("framed", 4)})
            values = digest(snap, fitted, self.session, tools, view, extra)
            if self.can_talk and self.sent_money != (told := (self.hub.earnings.version, int(self.hub.earnings.played // 60), len(self.hub.contracts.events))):
                self.sent_money = told
                await asyncio.to_thread(self.write, money_message(self.hub.earnings))
            if self.can_mark and self.sent_spots != self.hub.spots.version:
                await asyncio.to_thread(self.write, *self.spots())
            if self.can_mark and (guide := self.hub.spots.guide()):  # at the top, in place of where you are, and on the compass
                values["lo"], values["lp"], values["gd"] = plain(guide["name"]), plain(guide["way"]), -1 if guide["heading"] is None else round(guide["heading"], 1)
            if self.memory.changed:
                await asyncio.to_thread(self.memory.save)
            self.shown_tabs = {t[0] for t in values.get("tb", ())}
            self.callouts.cut_at = self.hub.cut_at
            sounds = [{"t": "snd", "n": name} for name in self.callouts.update(values) if self.can_talk]
            warn(values, self.callouts, self.session)
            await asyncio.to_thread(self.write, values, *sounds)
            state = (snap["state"].get("vehicle") or {}).get("state") or {}
            flying, ship = state.get("class_name") or "", picture(state, self.sent_ship or "generic")
            if ship != self.sent_ship or (self.ship_due and time.time() > self.ship_due):
                self.sent_ship, self.ship_due = ship, time.time() + 5  # under a second, only when you change ships or it changes shape
                self.paint(ship_messages(ship))
                print(f"[panel] ship picture: {ship}" + (f" (no picture for {flying})" if flying and ship == "generic" else ""),
                      flush=True)

    # -- which link --------------------------------------------------------------------------------------
    def usb_port(self) -> str | None:
        name = find_port() if self.want == "auto" else self.want
        return name if name and time.time() > self.deaf.get(name, 0) else None

    def connect(self):
        """The USB cable if there is one, else Wi-Fi."""
        why = "not plugged in"
        if name := self.usb_port():
            try:
                return UsbLink(name), ""
            except OSError as err:
                why = str(err)
        if self.want == "auto" and (link := panel_link.find_wifi(self.key)):
            return link, ""
        return None, why

    def panel_on(self, name: str) -> bool:
        """Whether a panel answers on a port that just appeared. Wi-Fi goes on meanwhile."""
        try:
            link = UsbLink(name)
        except OSError:
            return False
        try:
            text, end = b"", time.time() + 6
            while time.time() < end:
                link.write(b'{"t":"hi"}\n')
                pause = time.time() + 0.5
                while time.time() < pause:
                    text += link.read()
                    if b'"dev":"sc-panel"' in text:
                        return True
        except OSError:
            pass
        finally:
            link.close()
        return False

    async def watch(self) -> None:
        """Ends when it is time to change links: the cable is back, or nothing answers on this one."""
        start = time.time()
        while True:
            await asyncio.sleep(1)
            if self.link.kind == "USB":
                if self.ready or self.want != "auto" or time.time() - start < 8:
                    continue
                self.deaf[self.link.name] = time.time() + 30  # another device with the same USB chip, or a panel being flashed
                return
            if not self.ready and time.time() - start > 5:
                return
            if name := self.usb_port():
                if await asyncio.to_thread(self.panel_on, name):
                    return
                self.deaf[name] = time.time() + 30

    async def serve(self) -> None:
        """One connection, from start to end."""
        self.ready = False
        lines: asyncio.Queue = asyncio.Queue()
        reading = threading.Thread(target=self.reader, args=(self.link, asyncio.get_running_loop(), lines), daemon=True)
        self.reading = True
        reading.start()
        tasks = {asyncio.create_task(self.feed()), asyncio.create_task(self.watch())}
        try:
            while True:
                getter = asyncio.create_task(lines.get())
                done, _ = await asyncio.wait({getter, *tasks}, return_when=asyncio.FIRST_COMPLETED)
                if ended := done & tasks:
                    getter.cancel()
                    for task in ended:
                        task.result()
                    return
                if (line := getter.result()) is None:
                    return
                await self.on_line(line)
        except OSError as err:
            if self.link.kind != "Screen":
                print(f"[panel] {err}", flush=True)
        finally:
            for task in tasks:
                task.cancel()
            self.reading = False
            if self.link.kind != "USB":
                self.link.close()  # wakes the reader
            await asyncio.to_thread(reading.join, 4)  # closing a serial port while a read is under way crashes Python
            with self.lock:
                self.link.close()

    async def run(self) -> None:
        said = ""
        while True:
            self.link, why = await asyncio.to_thread(self.connect)
            if not self.link:
                if why != said:
                    said = why
                    print(f"[panel] waiting: {why}", flush=True)
                await asyncio.sleep(1)
                continue
            said, name, kind = "", self.link.name, self.link.kind
            await self.serve()
            print(f"[panel] {kind} {name}: disconnected", flush=True)
            await asyncio.sleep(0.3)
