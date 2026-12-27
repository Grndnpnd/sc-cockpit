"""SC Cockpit bridge.

Connects to Star Citizen's local telemetry gRPC service (GameTelemetryService,
127.0.0.1:2942 by default), keeps the latest state of every frame section and
serves it to panels and browsers over a WebSocket. Panels send button presses
back, which the bridge forwards to the game as TriggerGameAction calls.

    python bridge/bridge.py            # talk to the running game
    python bridge/bridge.py --mock     # fake game data, for building the UI

Open http://127.0.0.1:8765/ for the test dashboard.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import math
import os
import random
import re
import secrets
import sys
import threading
import time
from collections import deque
from pathlib import Path

import grpc
from aiohttp import WSMsgType, web
from google.protobuf.json_format import MessageToDict

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import sc_telemetry_pb2 as pb
    import sc_telemetry_pb2_grpc as pbg
except ModuleNotFoundError:
    sys.exit("The game's telemetry schema is missing. Run setup.ps1, or tools\\update_proto.py.")
import game_files  # noqa: E402
from earnings import Contracts, Earnings  # noqa: E402
from spots import FILE as SPOTS_FILE, Clipboard, Clock, Spots  # noqa: E402
from helmet import HelmetLog  # noqa: E402
from memory import FILE as SHIPS_FILE  # noqa: E402
from memory import Memory  # noqa: E402
from panel_link import KEY_FILE, load_key_text  # noqa: E402
from screens import LOCAL, Screens, guard, is_local, sign  # noqa: E402
from serial_panel import SerialPanel  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "dashboard"
SECTIONS = ("vehicle", "weapons", "actor", "force_feedback", "turret", "game")


def to_dict(message) -> dict:
    """Protobuf message -> plain dict, keeping field names and default values."""
    return MessageToDict(
        message,
        preserving_proto_field_name=True,
        always_print_fields_with_no_presence=True,
    )


def read_passphrase(profile: str) -> str | None:
    """The telemetry passphrase: $SC_TELEMETRY_PASSPHRASE, else the game profile.

    The game makes one when Game Telemetry is turned on in Options and saves it
    in the profile's attributes.xml. Never printed or sent to the UI.
    """
    env = os.environ.get("SC_TELEMETRY_PASSPHRASE")
    if env:
        return env.strip()
    try:
        text = Path(profile).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for pattern in (
        r'name="GameTelemetryPassphrase"\s+value="([^"]*)"',
        r'value="([^"]*)"\s+name="GameTelemetryPassphrase"',
    ):
        match = re.search(pattern, text)
        if match and match.group(1):
            return html.unescape(match.group(1))
    return None


# Modes that a spoken command can go to from anywhere: the master mode they need, and the game's own action if it has one.
MODES = {"COMBAT": ("_SCM", "v_set_guns_mode"), "MISSILE": ("_SCM", None), "QUANTUM_NAVIGATION": ("_NAVIGATION", "v_set_quantum_mode")}


class Hub:
    """Latest game state plus the connected panels."""

    def __init__(self, mock: bool):
        self.mock = mock
        self.state: dict[str, dict | None] = {s: None for s in SECTIONS}
        self.seen: dict[str, float] = {}
        self.header: dict | None = None
        self.events: deque = deque(maxlen=40)
        self.actions: list[dict] = []
        self.actions_error = ""
        self.link = {"status": "starting", "detail": "", "since": time.time()}
        self.frames, self.last_frame = 0, 0.0
        self.stub: pbg.GameTelemetryServiceStub | None = None
        self.metadata: list[tuple[str, str]] = []
        self.clients: set[web.WebSocketResponse] = set()
        self.dirty = True
        self.mock_toggles: dict = {}
        self.helmet = HelmetLog(None)
        self.contracts = Contracts()
        self.earnings = Earnings(self.contracts)
        self.spots = Spots()
        self.clock = Clock()
        self.boom_off = 0.0  # when it was stopped from here
        self.boom: tuple[float, str] | None = None  # (since when, seat) of a self-destruct started from here
        self.keeping: asyncio.Task | None = None
        self.pressed, self.stepped = 0, 0.0
        self.cut_at = -1e9  # when the engines or the power were last switched off from here
        self.down: tuple[float, bool] | None = None  # (since when, dead) while you lie on the ground
        self.contract: tuple[int, dict] | None = None  # (revision, details) as last sent

    # -- game side -------------------------------------------------------
    def clear(self) -> None:
        """The game is gone or stuck: forget the last picture, so nothing old is shown as if it were now."""
        self.state = {s: None for s in SECTIONS}
        self.contract = self.down = self.boom = None
        self.dirty = True

    def set_link(self, status: str, detail: str = "") -> None:
        if (status, detail) != (self.link["status"], self.link["detail"]):
            self.link = {"status": status, "detail": detail, "since": time.time()}
            print(f"[game] {status} {detail}".rstrip(), flush=True)
            self.dirty = True

    def apply(self, frame: pb.TelemetryStreamResponse) -> None:
        now = self.last_frame = time.time()
        self.frames += 1
        if frame.HasField("header"):
            self.header = to_dict(frame.header)
            self.clock.tick(frame.header.game_time_unix_ms, now)
        # Every frame is a full snapshot (seen live 12-20: vehicle/actor/weapons
        # in 577 of 577 frames from a pilot seat), so a missing section means
        # "does not apply now" (no ship, at the menu) and is cleared.
        for section in SECTIONS:
            if frame.HasField(section):
                self.state[section] = to_dict(getattr(frame, section))
                self.seen[section] = now
            else:
                self.state[section] = None
        self.keep_contract()
        if frame.HasField("events"):
            for event in frame.events.events:
                name = pb.GameEvent.GameEventType.Name(event.type)
                if name.endswith("ACTOR_DEAD"):
                    self.helmet.died()
                self.events.appendleft(
                    {"t": int(now * 1000), "type": name.removeprefix("GAME_EVENT_TYPE_")}
                )
        self.watch_health(now)
        self.name_ship()
        me = (self.state["actor"] or {}).get("state") or {}
        self.earnings.update(me.get("player_name") or "", int(me.get("uec_balance") or 0), now)
        self.dirty = True

    def watch_health(self, now: float) -> None:
        """The game has an ACTOR_DOWNED event but does not send it (seen live 12-23): health goes to 0 and either
        climbs again, when somebody revives you, or an ACTOR_DEAD event follows. So work it out from the health."""
        health = ((self.state["actor"] or {}).get("vitals") or {}).get("health") or {}
        if not health.get("max"):  # the menu, or between dying and waking up
            self.down = None
            return
        recent = [e["type"] for e in self.events if now * 1000 - e["t"] < 3000]
        note = ""
        if (health.get("current") or 0) <= 0:
            if self.down is None:
                self.down = (now, False)
                note = "" if {"ACTOR_DOWNED", "ACTOR_DEAD"} & set(recent) else "ACTOR_DOWNED"
            if "ACTOR_DEAD" in recent:
                self.down = (self.down[0], True)
        elif self.down:
            note = "" if self.down[1] else "ACTOR_REVIVED"
            self.down = None
        if note:
            self.events.appendleft({"t": int(now * 1000), "type": note})

    def keep_contract(self) -> None:
        """The one exception to full snapshots (seen live 12-22): the tracked contract's details come
        only in the frame where its revision changes. Later frames carry just the revision, so put the
        details back while it stays the same."""
        if (self.state["game"] or {}).get("state") == "GAME_STATE_FRONT_END":
            self.contract = None
        contract = ((self.state["actor"] or {}).get("state") or {}).get("tracked_contract")
        if not contract:
            return
        revision = contract.get("revision", 0)
        if contract.get("details"):
            self.contract = (revision, contract["details"])
        elif self.contract and self.contract[0] == revision:
            contract["details"] = self.contract[1]

    def name_ship(self) -> None:
        """A ship newer than the player's language file arrives as "@vehicle_Name...": use its class name
        (RSI_Constellation_Mk5_Centaurus -> Constellation Mk5 Centaurus)."""
        ship = (self.state["vehicle"] or {}).get("state") or {}
        if str(ship.get("name", "")).startswith("@") and "_" in ship.get("class_name", ""):
            ship["name"] = ship["class_name"].split("_", 1)[1].replace("_", " ")

    def set_actions(self, actions: list[dict], error: str = "") -> None:
        self.actions = sorted(
            actions, key=lambda a: (a.get("category", ""), a.get("action_name", ""))
        )
        self.actions_error = error
        self.broadcast_now({"type": "actions", "actions": self.actions, "error": error})

    # -- panel side ------------------------------------------------------
    def snapshot(self) -> dict:
        return {
            "type": "state",
            "mock": self.mock,
            "link": {**self.link, "status": "stalled"} if self.stalled() else self.link,
            "frames": self.frames,
            "header": self.header,
            "seen": self.seen,
            "server_time": time.time(),
            "state": self.state,
            "events": list(self.events)[:20],
            "helmet": self.helmet_state(),
            "down": self.down,
            "boom": self.boom,
            "boom_off": self.boom_off,
            "money": self.earnings.summary(),
        }

    def stalled(self) -> bool:
        """Connected, but the last frame is old: do not call it live."""
        return not self.mock and self.link["status"] == "live" and time.time() - max(self.last_frame, self.link["since"]) > 3

    def helmet_state(self) -> str:
        """"on", "off", or "" when not sure or not in the game."""
        me = ((self.state["actor"] or {}).get("state") or {}).get("player_name", "")
        if (self.state["game"] or {}).get("state") != "GAME_STATE_IN_GAME" or not me:
            return ""
        return "on" if self.mock else self.helmet.state(me)

    def broadcast_now(self, payload: dict) -> None:
        text = json.dumps(payload, separators=(",", ":"))
        for ws in list(self.clients):
            if ws.closed:
                self.clients.discard(ws)
            else:
                asyncio.ensure_future(ws.send_str(text))

    async def trigger(self, name: str, hold_ms: int | None) -> dict:
        self.pressed += 1
        if name in ("v_power_toggle", "v_power_set_off", "v_power_toggle_thrusters", "v_power_set_thrusters_off"):
            self.cut_at = time.monotonic()
        if self.keeping and ("vtol" in name or name == "v_flightready"):
            self.keeping.cancel()
            self.keeping = None
        vtol = self.vtol() == "DEPLOYED"
        result = await (self.flight_mode() if name == "v_set_flight_mode" else self.send_action(name, hold_ms))
        if result["status"] == "OK":
            if name == "v_flightready" and vtol:
                self.keeping = asyncio.create_task(self.keep_vtol())
            elif name == "v_self_destruct":  # the same action stops it
                me = (self.state["actor"] or {}).get("state") or {}
                self.boom_off = time.time() if self.boom else 0.0
                self.boom = None if self.boom else (time.time(), me.get("seat_name") or "")
        return result

    def vtol(self) -> str:
        flight = ((self.state["vehicle"] or {}).get("state") or {}).get("flight") or {}
        return str((flight.get("state") or {}).get("vtol") or "").removeprefix("VEHICLE_COMPONENT_DEPLOYMENT_STATE_")

    async def keep_vtol(self) -> None:
        """The game folds VTOL in at Flight ready (seen 0.3 s after it, 12-25), and a heavy ship needs it to lift off: put it
        back once, as part of the same press. Touching VTOL or Flight ready again stops this."""
        end = time.monotonic() + 8
        while time.monotonic() < end:
            await asyncio.sleep(0.1)
            if self.vtol() == "RETRACTED":
                await self.send_action("v_vtol_on", None)
                print("[bridge] VTOL back out after Flight ready", flush=True)
                return

    async def flight_mode(self) -> dict:
        """Back from mining, salvage or scan mode to plain flying. The game only has its flight mode in NAV; in SCM it answers
        OK to the action and does nothing (seen live 12-23), because guns mode is the plain one there."""
        master = ((self.state["vehicle"] or {}).get("state") or {}).get("master_mode") or {}
        scm = str(master.get("mode", "")).endswith("_SCM")
        return await self.send_action("v_set_guns_mode" if scm else "v_set_flight_mode", None)

    async def to_mode(self, want: str) -> str:
        """Goes to one of MODES from any other, and answers "OK" or why not. The game has no action for missile mode and may
        ignore the others, so this steps through the modes until the right one comes up."""
        self.pressed += 1
        count, (master, direct) = self.pressed, MODES[want]
        ship = lambda: ((self.state["vehicle"] or {}).get("state") or {})  # noqa: E731
        in_master = lambda: str((ship().get("master_mode") or {}).get("mode", "")).endswith(master)  # noqa: E731
        there = lambda: self.operator_mode().endswith(f"MODE_{want}")  # noqa: E731

        async def until(ready, seconds: float) -> bool:
            end = time.monotonic() + seconds
            while not ready() and time.monotonic() < end:
                await asyncio.sleep(0.05)
            return ready()

        async def send(name: str) -> str:
            await asyncio.sleep(max(0, self.stepped + STEP - time.monotonic()))
            result = await self.send_action(name, None)
            self.stepped = time.monotonic()
            return result["status"]

        if not ship() or not self.operator_mode():
            return "only in a ship's seat"
        if str((ship().get("quantum_travel") or {}).get("state", "")).endswith(("_ALIGNING", "_TRAVELING")):
            return "not during a jump"
        if not in_master():
            if (status := await send("v_master_mode_set_scm" if master == "_SCM" else "v_master_mode_set_nav")) != "OK":
                return status
            if not await until(in_master, 2):
                return "the ship did not switch"
            await until(there, 0.4)
        if not there() and direct:
            if (status := await send(direct)) != "OK":
                return status
            await until(there, 0.6)
        start = self.operator_mode()
        for _ in range(9):
            if there():
                return "OK"
            if self.pressed != count:
                return "stopped, you pressed something else"
            before = self.operator_mode()
            if (status := await send("v_operator_mode_cycle_forward")) != "OK":
                return status
            if not await until(lambda: self.operator_mode() != before, 1) or self.operator_mode() == start:
                break
        return "OK" if there() else "this ship does not have it"

    def operator_mode(self) -> str:
        return str(((self.state["actor"] or {}).get("state") or {}).get("operator_mode", ""))

    async def send_action(self, name: str, hold_ms: int | None) -> dict:
        if self.mock:
            return mock_trigger(self, name, hold_ms)
        if self.stub is None:
            return {"status": "NOT_CONNECTED", "message": "The game is not connected."}
        request = pb.TriggerGameActionRequest(action_name=name)
        if hold_ms:
            request.hold_ms = int(hold_ms)
        try:
            reply = await self.stub.TriggerGameAction(
                request, metadata=self.metadata, timeout=3
            )
        except grpc.aio.AioRpcError as err:
            return {"status": err.code().name, "message": err.details() or ""}
        status = pb.TriggerGameActionStatus.Name(reply.status)
        return {
            "status": status.removeprefix("TRIGGER_GAME_ACTION_STATUS_"),
            "message": reply.message,
        }


async def refresh_actions(hub: Hub) -> None:
    if hub.mock:
        hub.set_actions(MOCK_ACTIONS)
        return
    if hub.stub is None:
        return
    try:
        reply = await hub.stub.ListTriggerableActions(
            pb.ListTriggerableActionsRequest(), metadata=hub.metadata, timeout=5
        )
        hub.set_actions([to_dict(a) for a in reply.actions])
    except grpc.aio.AioRpcError as err:
        hub.set_actions([], f"{err.code().name}: {err.details() or ''}")


STEP = 0.4  # seconds between the steps of one spoken mode command: the game refused two 0.19 s apart and took one at 0.26
STALLED = 15  # seconds without a frame (there should be 19 a second) before the game counts as hung


async def game_loop(hub: Hub, address: str, profile: str) -> None:
    """Keep a telemetry stream open to the game, reconnecting forever."""
    while True:
        passphrase = read_passphrase(profile)
        hub.metadata = [("authorization", f"Bearer {passphrase}")] if passphrase else []
        try:
            async with grpc.aio.insecure_channel(address) as channel:
                hub.stub = pbg.GameTelemetryServiceStub(channel)
                hub.set_link("connecting", address)
                stream = hub.stub.TelemetryStream(
                    pb.TelemetryStreamRequest(), metadata=hub.metadata
                )
                first = True
                while (frame := await asyncio.wait_for(stream.read(), STALLED)) is not grpc.aio.EOF:
                    if first:
                        first = False
                        hub.contract = None
                        hub.set_link("live", address)
                        asyncio.ensure_future(refresh_actions(hub))
                    hub.apply(frame)
                hub.set_link("disconnected", "The game closed the stream.")
        except grpc.aio.AioRpcError as err:
            detail = f"{err.code().name}: {err.details() or ''}"
            if err.code() == grpc.StatusCode.UNAVAILABLE:
                detail = (
                    f"Nothing on {address}. Start the game and turn on "
                    "Game Telemetry in Options."
                )
            elif err.code() == grpc.StatusCode.UNAUTHENTICATED and not passphrase:
                detail = (
                    "No passphrase yet: turn on Game Telemetry in Options, "
                    "or set SC_TELEMETRY_PASSPHRASE."
                )
            hub.set_link("disconnected", detail)
        except asyncio.TimeoutError:
            hub.set_link("disconnected", "The game stopped sending.")
        except Exception as err:  # keep the bridge alive whatever happens
            hub.set_link("error", repr(err))
        hub.stub = None
        hub.clear()
        await asyncio.sleep(2)


async def helmet_loop(hub: Hub) -> None:
    while True:
        if await asyncio.to_thread(hub.helmet.poll):
            hub.dirty = True
        await asyncio.sleep(0.4)


async def spots_loop(hub: Hub) -> None:
    """Waits for the place the game copies when you type /showlocation in its chat."""
    clipboard, loop, copied = Clipboard(), asyncio.get_running_loop(), asyncio.Queue()

    def watch() -> None:  # often, and in its own thread: a planet's ground can move 70 m in a tenth of a second
        while True:
            time.sleep(0.01)
            now = time.time()
            if text := clipboard.look():
                loop.call_soon_threadsafe(copied.put_nowait, (text, now))

    if clipboard.on:
        threading.Thread(target=watch, daemon=True).start()
    while True:
        text, now = await copied.get()
        actor = (hub.state["actor"] or {}).get("state")
        if actor and hub.link["status"] == "live" and not hub.stalled():
            if hub.spots.copied(text, actor.get("location"), hub.clock.at(now)):
                print("[spots] the game copied where you are", flush=True)


async def broadcast_loop(hub: Hub, rate: float) -> None:
    stalled = False
    while True:
        await asyncio.sleep(1 / rate)
        if hub.stalled() != stalled:  # nothing arrives to say so by itself
            stalled, hub.dirty = not stalled, True
        if hub.dirty and hub.clients:
            hub.dirty = False
            hub.broadcast_now(hub.snapshot())


# -- mock game -----------------------------------------------------------

# The real whitelist from LIVE 5.0 (actions_live.json, captured 2026-12-20).
MOCK_ACTIONS = json.loads(
    (Path(__file__).resolve().parent / "actions_live.json").read_text(encoding="utf-8")
)["actions"]

ANN = pb.VehicleAnnunciator.AnnunciatorState
GEAR = pb.VehicleComponentDeploymentState

# Mock-only: which actions flip which fake state, and on/off variants.
MOCK_TOGGLES = {
    "v_toggle_landing_system": "gear_up", "v_vtol_toggle": "vtol",
    "v_ifcs_toggle_esp": "esp_off", "v_ifcs_toggle_gforce_safety": "gsafe_off",
    "v_power_toggle": "power_off", "v_power_toggle_thrusters": "thr_off",
    "v_power_toggle_shields": "shld_off", "v_power_toggle_weapons": "wpn_off",
    "v_lights": "lights", "v_toggle_all_doors": "doors_open",
    "v_toggle_all_doorlocks": "doors_locked", "v_toggle_qdrive_engagement": "qt",
}
MOCK_SETS = {
    "v_deploy_landing_system": ("gear_up", False), "v_retract_landing_system": ("gear_up", True),
    "v_vtol_on": ("vtol", True), "v_vtol_off": ("vtol", False),
    "v_ifcs_gsafe_on": ("gsafe_off", False), "v_ifcs_gsafe_off": ("gsafe_off", True),
    "v_power_set_on": ("power_off", False), "v_power_set_off": ("power_off", True),
    "v_power_set_shields_on": ("shld_off", False), "v_power_set_shields_off": ("shld_off", True),
    "v_power_set_thrusters_on": ("thr_off", False), "v_power_set_thrusters_off": ("thr_off", True),
    "v_power_set_weapons_on": ("wpn_off", False), "v_power_set_weapons_off": ("wpn_off", True),
    "v_lights_on": ("lights", True), "v_lights_off": ("lights", False),
    "v_open_all_doors": ("doors_open", True), "v_close_all_doors": ("doors_open", False),
    "v_lock_all_doors": ("doors_locked", True), "v_unlock_all_doors": ("doors_locked", False),
    "v_master_mode_set_nav": ("nav", True), "v_master_mode_set_scm": ("nav", False),
}


def mock_trigger(hub: Hub, name: str, hold_ms: int | None) -> dict:
    known = {a["action_name"] for a in MOCK_ACTIONS}
    if name not in known:
        return {"status": "UNKNOWN_ACTION", "message": f"(mock) {name}"}
    t = hub.mock_toggles
    if name in MOCK_TOGGLES:
        key = MOCK_TOGGLES[name]
        t[key] = not t.get(key, False)
    elif name in MOCK_SETS:
        key, value = MOCK_SETS[name]
        t[key] = value
    elif name in MOCK_MODES:
        t["mode"] = MOCK_MODES[name]
    elif name == "v_operator_mode_cycle_forward":
        t["mode"] = MOCK_CYCLE.get(t.get("mode"), pb.ACTOR_OPERATOR_MODE_COMBAT)
    elif name == "v_master_mode_cycle":
        t["nav"] = not t.get("nav", False)
    return {"status": "OK", "message": f"(mock) {name} hold_ms={hold_ms or 0}"}


# The demo changes ship every 40 seconds.
MOCK_SHIPS = [("Asgard", "ANVL_Asgard", "Anvil Aerospace"), ("Prospector", "MISC_Prospector", "MISC"),
              ("Vulture", "DRAK_Vulture", "Drake Interplanetary"), ("Cutlass Black", "DRAK_Cutlass_Black", "Drake Interplanetary"),
              ("Gladius", "AEGS_Gladius", "Aegis Dynamics"), ("100i", "ORIG_100i", "Origin Jumpworks"),
              ("Carrack", "ANVL_Carrack", "Anvil Aerospace")]
MOCK_MODES = {"v_set_mining_mode": pb.ACTOR_OPERATOR_MODE_MINING, "v_set_salvage_mode": pb.ACTOR_OPERATOR_MODE_SALVAGE,
              "v_set_scan_mode": pb.ACTOR_OPERATOR_MODE_SCANNING, "v_set_flight_mode": pb.ACTOR_OPERATOR_MODE_FLIGHT}

MOCK_CYCLE = {pb.ACTOR_OPERATOR_MODE_COMBAT: pb.ACTOR_OPERATOR_MODE_MISSILE,
              pb.ACTOR_OPERATOR_MODE_MISSILE: pb.ACTOR_OPERATOR_MODE_SCANNING}


async def mock_loop(hub: Hub) -> None:
    hub.set_link("live", "mock game")
    await refresh_actions(hub)
    seq, t0, balance = 0, time.time(), 1_284_350
    gear_state, gear_change = GEAR.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED, 0.0
    while True:
        await asyncio.sleep(0.1)
        seq += 1
        t = time.time() - t0
        toggles = hub.mock_toggles
        f = pb.TelemetryStreamResponse()
        f.header.sequence = seq
        f.header.game_time_unix_ms = int(time.time() * 1000)

        # Gear animates through deploying/retracting when its action is pressed.
        want_down = not toggles.get("gear_up", False)
        target = (GEAR.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED if want_down
                  else GEAR.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED)
        if gear_state != target and gear_change == 0:
            gear_change = time.time()
            gear_state = (GEAR.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYING if want_down
                          else GEAR.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTING)
        if gear_change and time.time() - gear_change > 2.5:
            gear_state, gear_change = target, 0.0
        landed = want_down and gear_state == target and (t % 90) < 15

        v = f.vehicle.state
        ship = MOCK_SHIPS[int(t / 40) % len(MOCK_SHIPS)]
        if toggles.get("ship") != ship:
            toggles["ship"], toggles["mode"] = ship, pb.ACTOR_OPERATOR_MODE_FLIGHT
        v.name, v.class_name, v.manufacturer = ship
        v.type = pb.VEHICLE_TYPE_SPACESHIP
        v.lights_enabled = toggles.get("lights", False)
        v.doors.open_state = (pb.VehicleDoorState.DOOR_OPEN_STATE_OPENED
                              if toggles.get("doors_open") else
                              pb.VehicleDoorState.DOOR_OPEN_STATE_CLOSED)
        v.doors.lock_state = (pb.VehicleDoorState.DOOR_LOCK_STATE_LOCKED
                              if toggles.get("doors_locked") else
                              pb.VehicleDoorState.DOOR_LOCK_STATE_UNLOCKED)
        v.health = 0.86
        v.master_mode.mode = (pb.VEHICLE_MASTER_MODE_NAVIGATION if toggles.get("nav")
                              else pb.VEHICLE_MASTER_MODE_SCM)
        v.master_mode.spooled = True

        fl = v.flight
        fl.state.is_landed = landed
        fl.state.gear = gear_state
        fl.state.vtol = (GEAR.VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED
                         if toggles.get("vtol") else
                         GEAR.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED)
        s = fl.settings
        s.ifcs_coupled.enabled = s.ifcs_coupled.active = True
        s.ifcs_esp.enabled = True
        s.ifcs_esp.active = not toggles.get("esp_off", False)
        s.ifcs_g_safe.enabled = True
        s.ifcs_g_safe.active = not toggles.get("gsafe_off", False)
        s.ifcs_cruise_mode.enabled = True
        s.ifcs_cruise_mode.active = False
        s.ifcs_speed_limiter.enabled = s.ifcs_speed_limiter.active = True
        s.ifcs_proximity_assist.enabled = s.ifcs_proximity_assist.active = True
        ins = fl.instruments
        ins.speed = 0 if landed else 180 + 120 * math.sin(t / 6)
        ins.hydrogen_fuel = 0.72 - (t % 600) / 3000
        ins.quantum_fuel = 0.64
        ins.g_meter.current, ins.g_meter.max = 1.0 if landed else 1.2 + 2.5 * abs(math.sin(t / 3)), 7.0
        ins.boost.output = max(0.0, math.sin(t / 2))
        ins.boost.engaged = ins.boost.output > 0.6
        ins.boost.reserves = 0.5 + 0.5 * math.cos(t / 9)
        ins.altitude = 1800 if landed else 1800 + 900 * math.sin(t / 15)
        ins.radar_altitude = 0 if landed else 1200 + 600 * math.sin(t / 15)
        ins.vertical_speed_indicator = 0 if landed else 60 * math.cos(t / 15)
        ins.atmospheric_density = 0.82
        ins.heading = 90 if landed else (t * 6) % 360

        p = v.power
        p.powerplants = not toggles.get("power_off", False)
        p.engines = p.powerplants and not toggles.get("thr_off", False)
        p.weapons = p.powerplants and not toggles.get("wpn_off", False)
        p.shield_generators = p.shield_emitters = (
            p.powerplants and not toggles.get("shld_off", False))
        p.coolers = p.life_support = p.gravity_generators = p.sensors = p.powerplants

        hit = (t % 30) < 2
        a = v.annunciators
        a.pwr = ANN.ANNUNCIATOR_STATE_NOMINAL if p.powerplants else ANN.ANNUNCIATOR_STATE_OFF
        a.wpn = ANN.ANNUNCIATOR_STATE_NOMINAL if p.weapons else ANN.ANNUNCIATOR_STATE_OFF
        a.thr = ANN.ANNUNCIATOR_STATE_NOMINAL if p.engines else ANN.ANNUNCIATOR_STATE_OFF
        a.shld = (ANN.ANNUNCIATOR_STATE_MINOR_FLASHING if hit else
                  ANN.ANNUNCIATOR_STATE_NOMINAL if p.shield_generators else
                  ANN.ANNUNCIATOR_STATE_OFF)
        a.cool = ANN.ANNUNCIATOR_STATE_MINOR_ON if (t % 50) > 44 else ANN.ANNUNCIATOR_STATE_NOMINAL
        a.qdrv = ANN.ANNUNCIATOR_STATE_NOMINAL
        a.radr = ANN.ANNUNCIATOR_STATE_NOMINAL
        a.prox = ANN.ANNUNCIATOR_STATE_MAJOR_FLASHING if landed is False and ins.radar_altitude < 700 else ANN.ANNUNCIATOR_STATE_OFF
        a.hit = ANN.ANNUNCIATOR_STATE_MAJOR_FLASHING if hit else ANN.ANNUNCIATOR_STATE_OFF
        a.misl = ANN.ANNUNCIATOR_STATE_OFF

        v.shields.level = 0.55 if hit else 0.93
        v.shields.faces.extend([0.95, 0.9 if not hit else 0.4, 0.88, 0.97])

        q = v.quantum_travel
        phase = t % 120
        if toggles.get("qt"):
            q.state = pb.QUANTUM_TRAVEL_STATE_TRAVELING
            q.eta_seconds = 42 - (t % 42)
            q.remaining_distance_m = 8.4e9 * q.eta_seconds / 42
        else:
            q.state = (pb.QUANTUM_TRAVEL_STATE_ALIGNING if phase < 20 else
                       pb.QUANTUM_TRAVEL_STATE_IDLE)
        q.spool_ratio = min(1.0, phase / 20)
        q.calibration_ratio = min(1.0, phase / 25)
        q.destination.id, q.destination.display_name = "orison", "Orison"

        w = f.weapons
        w.preset_index, w.preset_name = 0, "All guns"
        for name in ("CF-337 Panther", "CF-337 Panther", "CF-227 Badger", "CF-227 Badger"):
            ws = w.weapons.add()
            ws.name, ws.is_powered, ws.ready_to_fire = name, p.weapons, p.weapons
            ws.contained_in_preset = True
        cm = w.countermeasures.add()
        cm.type, cm.amount = pb.Countermeasures.COUNTERMEASURE_TYPE_DECOY, 24
        cm = w.countermeasures.add()
        cm.type, cm.amount = pb.Countermeasures.COUNTERMEASURE_TYPE_NOISE, 8

        ac = f.actor
        ac.vitals.health.current, ac.vitals.health.max = 92, 100
        ac.vitals.oxygen.current, ac.vitals.oxygen.max = 100, 100
        ac.vitals.hunger.current, ac.vitals.hunger.max = 64, 100
        ac.vitals.thirst.current, ac.vitals.thirst.max = 48, 100
        ac.vitals.body_temperature.current, ac.vitals.body_temperature.max = 36.8, 42
        ac.vitals.heart_rate = 74 + 12 * abs(math.sin(t / 8)) + (30 if hit else 0)
        ac.vitals.gravity, ac.vitals.pressure = 0.0, 1.0
        ac.state.locomotion = pb.ACTOR_LOCOMOTION_STATE_SEATED
        ac.state.crew_role = pb.ACTOR_CREW_ROLE_PILOT
        ac.state.seat_name = "Pilot seat"
        ac.state.operator_mode = toggles["mode"]
        if seq % 50 == 0:
            balance += random.choice((0, 0, 0, 1500, -320))
        ac.state.uec_balance = balance
        ac.state.crime_stat = 0
        ac.state.player_name = "MockPilot"
        for loc_id, loc_name in (("stanton", "Stanton"), ("crusader", "Crusader"),
                                 ("orison_space", "Above Orison")):
            ln = ac.state.location.hierarchy.add()
            ln.id, ln.display_name = loc_id, loc_name
        ac.state.location.jurisdiction.display_name = "Crusader Industries"
        ac.state.location.armistice_zone = (t % 90) < 15
        con = ac.state.tracked_contract
        con.revision = 3
        con.details.contract_id = "mock-1"
        con.details.title = "Cargo Haul: Orison to Seraphim"
        con.details.giver_name = "Covalex"
        con.details.current_objective.text = "Deliver 12 SCU of Agricium to Seraphim Station"
        con.details.objectives_completed, con.details.objectives_total = 1, 3
        con.details.ends_at_unix_ms = int((t0 + 3600) * 1000)
        ac.environment.external_temperature = -18
        ac.environment.breathable_atmosphere = False

        g = f.game
        g.state = pb.GAME_STATE_IN_GAME
        g.game_mode = "PU"
        g.debug.fps = 58 + 6 * math.sin(t)
        g.debug.frame_time_ms = 1000 / g.debug.fps
        g.debug.network.ping_ms = 38 + 5 * math.sin(t / 4)
        g.debug.server.fps = 21
        g.debug.shard_name = "US-East mock"

        if seq % 300 == 150:
            f.events.events.add().type = pb.GameEvent.GAME_EVENT_TYPE_ACTOR_ENTER_SEAT
        hub.apply(f)


# -- web side ------------------------------------------------------------

def make_app(hub: Hub, panel_key: str | None) -> web.Application:
    def allowed(request: web.Request) -> bool:
        """Local browsers may press buttons; LAN panels need the panel key."""
        if is_local(request):
            return True
        key = request.query.get("key") or request.headers.get("X-Panel-Key", "")
        return bool(panel_key) and secrets.compare_digest(key, panel_key)

    async def index(_request):
        return web.FileResponse(DASHBOARD / "index.html")

    async def api_state(_request):
        return web.json_response(hub.snapshot())

    async def api_actions(_request):
        return web.json_response({"actions": hub.actions, "error": hub.actions_error})

    async def api_trigger(request):
        if not allowed(request):
            return web.json_response({"status": "FORBIDDEN"}, status=403)
        body = await request.json()
        result = await hub.trigger(body.get("action", ""), body.get("hold_ms"))
        return web.json_response(result)

    async def ws_handler(request):
        ws = web.WebSocketResponse(heartbeat=15)
        await ws.prepare(request)
        can_press = allowed(request)
        hub.clients.add(ws)
        await ws.send_str(json.dumps(hub.snapshot()))
        await ws.send_str(json.dumps(
            {"type": "actions", "actions": hub.actions, "error": hub.actions_error,
             "can_press": can_press}))
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(msg.data)
                except ValueError:
                    continue
                if data.get("type") == "trigger":
                    if not can_press:
                        result = {"status": "FORBIDDEN", "message": "Panel key needed."}
                    else:
                        result = await hub.trigger(data.get("action", ""), data.get("hold_ms"))
                    await ws.send_str(json.dumps(
                        {"type": "trigger_result", "id": data.get("id"),
                         "action": data.get("action"), **result}))
                elif data.get("type") == "refresh_actions":
                    await refresh_actions(hub)
        finally:
            hub.clients.discard(ws)
        return ws

    app = web.Application(middlewares=[guard])
    app.on_response_prepare.append(sign)
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/api/state", api_state)
    app.router.add_get("/api/actions", api_actions)
    app.router.add_post("/api/trigger", api_trigger)
    app.router.add_static("/static/", DASHBOARD)
    return app


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--mock", action="store_true", help="fake game data")
    parser.add_argument("--game", default="127.0.0.1:2942", help="game telemetry address")
    parser.add_argument("--profile", help="game attributes.xml (found by itself if left out)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="where panels connect; 0.0.0.0 lets other screens on your network in")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--screens-port", type=int, default=8766, help="where tablets and phones connect, once you have added one")
    parser.add_argument("--rate", type=float, default=10, help="updates per second to panels")
    parser.add_argument("--panel", default="auto",
                        help="the USB panel's port: auto, a name like COM13, or off")
    args = parser.parse_args()

    hub = Hub(mock=args.mock)
    panel_key = None if args.host in LOCAL else load_key_text()
    app = make_app(hub, panel_key)
    memory = Memory(None if args.mock or args.panel == "off" else SHIPS_FILE)
    screens = Screens(hub, args.rate, memory, args.screens_port)
    screens.pages(app, "/screen/")
    screens.setup(app, DASHBOARD)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, args.host, args.port).start()
    print(f"[bridge] tablets, phones and touch monitors: http://127.0.0.1:{args.port}/screens", flush=True)
    print(f"[bridge] dashboard: http://127.0.0.1:{args.port}/", flush=True)
    await screens.listen()
    if panel_key:
        print(f"[bridge] LAN panels: ws://<this PC>:{args.port}/ws?key=<{KEY_FILE.name}>",
              flush=True)

    source = mock_loop(hub) if args.mock else game_loop(hub, args.game, args.profile or game_files.profile())
    if not args.mock and game_files.live_folder():
        hub.helmet = HelmetLog(game_files.live_folder() / "Game.log")
        hub.helmet.readers.append(hub.contracts.line)
        hub.earnings = Earnings(hub.contracts, ROOT / "bridge" / "session.json")
    if not args.mock:
        hub.spots = Spots(SPOTS_FILE)
    jobs = [source, broadcast_loop(hub, args.rate), helmet_loop(hub)] + ([] if args.mock else [spots_loop(hub)])
    if args.panel != "off":
        jobs.append(SerialPanel(hub, args.panel, args.rate, memory).run())
    await asyncio.gather(*jobs)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
