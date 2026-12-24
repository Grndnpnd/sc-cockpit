"""Check what the bridge adds to what the game sends: a tracked contract's details (sent only once
per revision) stay on screen, a ship without a translated
name gets a readable one, and the helmet is read from the game's log.

    python tools/repairs_test.py
"""
import asyncio
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
import bridge  # noqa: E402
from bridge import pb  # noqa: E402
from helmet import HelmetLog  # noqa: E402

hub, failed = bridge.Hub(True), 0


def send(revision=None, title=None, state="GAME_STATE_IN_GAME"):
    frame = pb.TelemetryStreamResponse()
    frame.game.state = pb.GameState.Value(state) if hasattr(pb, "GameState") else 0
    frame.actor.state.uec_balance = 1
    if revision is not None:
        frame.actor.state.tracked_contract.revision = revision
    if title:
        frame.actor.state.tracked_contract.details.title = title
    hub.apply(frame)
    return (((hub.state["actor"]["state"].get("tracked_contract") or {}).get("details")) or {}).get("title")


def ship(name, class_name):
    frame = pb.TelemetryStreamResponse()
    frame.vehicle.state.name, frame.vehicle.state.class_name = name, class_name
    hub.apply(frame)
    return hub.state["vehicle"]["state"].get("name")


for name, got, want in [
    ("nothing tracked", send(0), None),
    ("just tracked", send(1, "A"), "A"),
    ("next frame, details left out", send(1), "A"),
    ("a different contract", send(2, "B"), "B"),
    ("still the different one", send(2), "B"),
    ("untracked: new revision, no details", send(3), None),
    ("tracked again", send(4, "C"), "C"),
    ("no contract section", send(), None),
    ("back at the main menu", send(4, state="GAME_STATE_FRONT_END"), None),
    ("a new game with the same revision", send(4), None),
    ("ship with no translation", ship("@vehicle_NameRSI_Constellation_Mk5_Andromeda", "RSI_Constellation_Mk5_Centaurus"),
     "Constellation Mk5 Centaurus"),
    ("ship with a normal name", ship("Anvil Asgard", "ANVL_Asgard"), "Anvil Asgard"),
]:
    failed += got != want
    print("PASS " if got == want else "FAIL ", name, "" if got == want else f"  got {got}, want {want}")

# -- helmet: lines as the game writes them
log = Path(tempfile.mkdtemp()) / "Game.log"
reader = HelmetLog(log)


def wear(second, port, item="helmet_01", number="77", player="Me"):
    with log.open("a", newline="") as fh:
        fh.write(f"<2026-12-23T06:00:{second:06.3f}Z> [Notice] <AttachmentReceived> Player[{player}] Attachment[{item}_{number}, "
                 f"{item}, {number}] Status[persistent] Port[{port}] Elapsed[1.0] [Team_CoreGameplayFeatures][Inventory]\r\n")


def helmet(name, want, *moves):
    global failed
    for move in moves:
        wear(*move)
    reader.poll()
    got = reader.state("Me")
    failed += got != want
    print("PASS " if got == want else "FAIL ", "helmet:", name, "" if got == want else f"  got {got!r}, want {want!r}")


log.touch()
SEAL = ("universal_necksock", "universal_necksock_01", "78")
helmet("nothing in the log yet", "")
helmet("spawned with it on", "on", (1, "Body_ItemPort", "body", "70"), (1, "Armor_Helmet"), (1, *SEAL))
helmet("taken off into the hand", "off", (5, "weapon_attach_hand_left"), (5, *SEAL))
helmet("clipped to the belt", "off", (8, "helmethook_attach"), (8, *SEAL))
helmet("put on", "on", (12, "Armor_Helmet"), (12, *SEAL))
helmet("a drink in the hand", "on", (14, "weapon_attach_hand_right", "Drink_beer", "90"))
helmet("somebody else's helmet comes off", "on", (15, "helmethook_attach", "helmet_02", "91", "Other"))
helmet("gone without a word, only the seal moved", "", (20, *SEAL))
helmet("spawned without one", "off", (30, "Body_ItemPort", "body", "71"), (30, *SEAL))
helmet("a different helmet", "on", (35, "Armor_Helmet", "helmet_03", "95"), (35, *SEAL))
reader.died()
helmet("died", "")
log.write_text("")
wear(40, "Armor_Helmet")
helmet("the game was restarted", "on")


def flight_button(master, mode, answers):
    """Presses Flight mode with a pretend game. `answers`: which actions change the mode, and to what."""
    async def play():
        game, sent = bridge.Hub(False), []
        game.state["vehicle"] = {"state": {"master_mode": {"mode": f"VEHICLE_MASTER_MODE_{master}"}}}
        game.state["actor"] = {"state": {"operator_mode": f"ACTOR_OPERATOR_MODE_{mode}"}}

        async def send_action(name, _hold):
            sent.append(name)
            if name in answers:
                game.state["actor"]["state"]["operator_mode"] = f"ACTOR_OPERATOR_MODE_{answers[name]}"
            return {"status": "OK", "message": ""}
        game.send_action = send_action
        await game.trigger("v_set_flight_mode", None)
        await asyncio.sleep(1.2)
        return sent
    return asyncio.run(play())


for name, got, want in [
    ("flight mode in SCM means guns", flight_button("SCM", "SALVAGE", {"v_set_guns_mode": "COMBAT"}), ["v_set_guns_mode"]),
    ("flight mode in NAV", flight_button("NAVIGATION", "MINING", {"v_set_flight_mode": "FLIGHT"}), ["v_set_flight_mode"]),
    ("steps on if the game ignores it", flight_button("NAVIGATION", "SALVAGE", {}), ["v_set_flight_mode", "v_operator_mode_cycle_forward"]),
    ("already flying: no stepping", flight_button("NAVIGATION", "FLIGHT", {}), ["v_set_flight_mode"]),
]:
    failed += got != want
    print("PASS " if got == want else "FAIL ", name, "" if got == want else got)


RINGS = {"SCM": ["COMBAT", "MISSILE", "SCANNING", "MINING"], "NAVIGATION": ["QUANTUM_NAVIGATION", "FLIGHT", "SCANNING"]}


def spoken_mode(want, master, mode, rings=RINGS, drive="IDLE", press_at=0, slow=0.0):
    """Asks for a mode with a pretend game that steps through `rings`. Gives the answer, the mode it ended in and the steps."""
    async def play():
        game, sent = bridge.Hub(False), []
        ship = {"master_mode": {"mode": f"VEHICLE_MASTER_MODE_{master}"}, "quantum_travel": {"state": f"QUANTUM_TRAVEL_STATE_{drive}"}}
        game.state["vehicle"], me = {"state": ship if mode else {}}, {"operator_mode": f"ACTOR_OPERATOR_MODE_{mode}"}
        game.state["actor"] = {"state": me if mode else {}}

        async def send_action(name, _hold):
            sent.append(name)
            if len(sent) == press_at:
                game.pressed += 1
            await asyncio.sleep(slow)
            now, at = ship["master_mode"]["mode"].rsplit("MODE_", 1)[1], me["operator_mode"].rsplit("MODE_", 1)[1]
            for word in ("SCM", "NAVIGATION"):
                if name == f"v_master_mode_set_{word[:3].lower()}" and now != word:
                    ship["master_mode"]["mode"], at = f"VEHICLE_MASTER_MODE_{word}", rings[word][0]
            if name == "v_operator_mode_cycle_forward":
                at = rings[now][(rings[now].index(at) + 1) % len(rings[now])]
            if name == "v_set_guns_mode" and now == "SCM":
                at = "COMBAT"
            me["operator_mode"] = f"ACTOR_OPERATOR_MODE_{at}"
            return {"status": "OK", "message": ""}
        game.send_action = send_action
        said = await game.to_mode(want)
        return said, me["operator_mode"].rsplit("MODE_", 1)[1], len(sent)
    return asyncio.run(play())


unarmed = {**RINGS, "SCM": ["COMBAT", "SCANNING"]}
for name, got, want in [
    ("missiles from guns", spoken_mode("MISSILE", "SCM", "COMBAT"), ("OK", "MISSILE", 1)),
    ("missiles from NAV", spoken_mode("MISSILE", "NAVIGATION", "FLIGHT"), ("OK", "MISSILE", 2)),
    ("missiles from mining, all the way round", spoken_mode("MISSILE", "SCM", "MINING"), ("OK", "MISSILE", 2)),
    ("missiles when already there", spoken_mode("MISSILE", "SCM", "MISSILE"), ("OK", "MISSILE", 0)),
    ("a ship without missiles ends where it was", spoken_mode("MISSILE", "SCM", "COMBAT", unarmed), ("this ship does not have it", "COMBAT", 2)),
    ("guns from NAV", spoken_mode("COMBAT", "NAVIGATION", "SCANNING"), ("OK", "COMBAT", 1)),
    ("quantum from SCM", spoken_mode("QUANTUM_NAVIGATION", "SCM", "MISSILE"), ("OK", "QUANTUM_NAVIGATION", 1)),
    ("quantum in NAV, the action ignored", spoken_mode("QUANTUM_NAVIGATION", "NAVIGATION", "FLIGHT"), ("OK", "QUANTUM_NAVIGATION", 3)),
    ("nothing during a jump", spoken_mode("MISSILE", "NAVIGATION", "QUANTUM_NAVIGATION", drive="TRAVELING"),
     ("not during a jump", "QUANTUM_NAVIGATION", 0)),
    ("a press stops the stepping", spoken_mode("MISSILE", "SCM", "SCANNING", press_at=1), ("stopped, you pressed something else", "MINING", 1)),
]:
    failed += got != want
    print("PASS " if got == want else "FAIL ", name, "" if got == want else got)
out = bridge.Hub(False)
out.state["vehicle"] = out.state["actor"] = None
got = asyncio.run(out.to_mode("MISSILE"))
failed += got != "only in a ship's seat"
print("PASS " if got == "only in a ship's seat" else "FAIL ", "no modes on foot")
sys.exit(bool(failed))
