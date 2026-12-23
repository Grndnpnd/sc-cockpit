"""Check the real panel with fake game data and pretend touches. Stop the bridge first. Never talks to the game.

    python tools/panel_test.py [presses]
"""
import asyncio
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
import bridge  # noqa: E402
import serial_panel as sp  # noqa: E402
import tabs  # noqa: E402

failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name + (f"   {detail}" if detail else ""), flush=True)


async def main():
    hub = bridge.Hub(True)
    got, hellos = [], []
    trigger = hub.trigger

    async def spy(name, hold):
        got.append(name)
        return await trigger(name, hold)
    hub.trigger = spy
    panel = sp.SerialPanel(hub, "auto", 10)
    on_line = panel.on_line

    async def listen(raw):
        if b'"hello"' in raw:
            hellos.append(raw)
        await on_line(raw)
    panel.on_line = listen
    # The made-up flight gets shot at every 30 s, which would change tab in the middle of a test.
    panel.tabs.was_hit = lambda *_: False
    jobs = [asyncio.create_task(bridge.mock_loop(hub)), asyncio.create_task(panel.run())]
    await asyncio.sleep(6)
    first = len(hellos)

    async def send(**m):
        await asyncio.to_thread(panel.write, m)

    async def touch(x, y, x2=None, y2=None, ms=90, wait=0.45):
        got.clear()
        await send(t="tap", x=x, y=y, x2=x if x2 is None else x2, y2=y if y2 is None else y2, ms=ms)
        await asyncio.sleep(wait + ms / 1000)
        return list(got)

    panel.tabs.jump = lambda *_: None  # stay on the page a test picked
    await send(t="page", n=0)
    await asyncio.sleep(0.5)
    r = await touch(770, 334, 1000, 334, 500)
    check("full slide engages quantum", r == ["v_toggle_qdrive_engagement"], str(r))
    r = await touch(770, 334, 880, 334, 400)
    check("half a slide does nothing", r == [], str(r))
    r = await touch(960, 334)
    check("tapping the slider does nothing", r == [], str(r))
    r = await touch(700, 250, 400, 250, 250, 0.7)
    check("swipe presses nothing", r == [], str(r))
    r = await touch(512, 140)
    check("swipe reached the Ship page; its nose is the lights", r == ["v_lights"], str(r))
    for name, at, want in (("gun badge", (512, 251), "v_power_toggle_weapons"), ("door badge", (512, 324), "v_toggle_all_doors"),
                           ("gear badge", (512, 397), "v_toggle_landing_system")):
        r = await touch(*at)
        check(name, r == [want], str(r))
    r = [await touch(512, 500), await touch(512, 500)]
    check("stern: the engines need a second tap", r == [[], ["v_power_toggle_thrusters"]], str(r))

    # Eject needs two taps. Put it on a big button for the test, on the panel only.
    await send(t="page", n=2)
    await send(t="q", p="p", l=[["v_eject", "Eject", sp.flags({"action_name": "v_eject"}), ""]])
    await asyncio.sleep(0.4)
    r = await touch(53, 545)
    check("one tap on Eject sends nothing", r == [], str(r))
    r = await touch(53, 545)
    check("a second tap sends it", r == ["v_eject"], str(r))
    await touch(53, 545)
    await asyncio.sleep(4)
    r = await touch(53, 545)
    check("a second tap 4 s later sends nothing", r == [], str(r))
    await asyncio.sleep(4)
    await asyncio.to_thread(panel.write, *sp.button_messages({"pilot": panel.buttons["pilot"]}, hub.actions))

    # Mining and salvage ships swap the right-hand switches for their own buttons; other ships do not.
    async def fly(name):
        bridge.MOCK_SHIPS[:] = [(name, name, "")]
        await asyncio.sleep(3)

    ships = list(bridge.MOCK_SHIPS)
    await send(t="page", n=1)
    for name, job in (("AEGS_Gladius", None), ("MISC_Prospector", "mining"), ("DRAK_Golem_OX", None), ("DRAK_Vulture", "salvage"),
                      ("GRIN_ROC", "mining"), ("GAMA_Hyun", "mining")):
        await fly(name)
        if not job:
            r = await touch(910, 96)
            check(f"{name}: normal switches", r == ["v_toggle_landing_system"], str(r))
            continue
        rows = sp.pick_tools(hub.snapshot(), panel.buttons, panel.session)
        r = [x for i in range(12) for x in await touch(856 + (i % 2) * 108, 89 + (i // 2) * 73)]
        want = [b["action"] for b in rows if b["action"] != "v_jettison_volatile_cargo"]
        check(f"{name}: 12 {job} buttons, and one tap does not jettison", len(rows) == 12 and r == want, "" if r == want else str(r))
    r = await touch(856, 162)  # the Hyun does both jobs, and its last button above went to salvage
    check("GAMA_Hyun: salvage mode brings the salvage buttons", r == ["v_salvage_focus_left"], str(r))
    await touch(964, 454)
    await asyncio.sleep(1)
    r = [x for _ in range(2) for x in await touch(856, 454)]
    check("back to mining, and a second tap jettisons", r == ["v_jettison_volatile_cargo"], str(r))

    # The tabs that come and go: each opens by itself, and every button on it sends its own action.
    del panel.tabs.jump
    modes = bridge.pb  # the game's names for the modes

    async def tab(name, mode, rows, spot):
        want, r = [b["action"] for b in rows if not b.get("confirm") and "jettison" not in b["action"]], []
        for i in range(len(rows)):
            if hub.mock_toggles.get("mode") != mode:  # some of the buttons change the mode
                hub.mock_toggles["mode"] = mode
                await asyncio.sleep(1.2)
            r += await touch(*spot(i))
        check(f"{name} tab: {len(rows)} buttons", r == want, "" if r == want else str(r))

    def row(i):
        return 68 + (i % 8) * 127, 490 + (i // 8) * 71

    await fly("AEGS_Gladius")
    await tab("Combat", modes.ACTOR_OPERATOR_MODE_MISSILE, panel.buttons["combat"], row)
    await tab("Scan", modes.ACTOR_OPERATOR_MODE_SCANNING, panel.buttons["scan"], lambda i: (130 + (i % 4) * 254, 130 + (i // 4) * 165))
    for name, job in (("MISC_Prospector", "mining"), ("DRAK_Vulture", "salvage")):
        await fly(name)
        await tab(job.capitalize(), getattr(modes, f"ACTOR_OPERATOR_MODE_{job.upper()}"), panel.buttons["tools"][job]["buttons"],
                  lambda i: (130 + (i % 4) * 254, 100 + (i // 4) * 110))
    panel.tabs.role = "gunner"
    await asyncio.sleep(1)
    await send(t="page", n=4)
    await asyncio.sleep(0.5)
    await tab("Turret", hub.mock_toggles["mode"], panel.buttons["turret"], row)
    panel.tabs.role = "auto"
    r, roles = [], tabs.ROLES
    for _ in roles:
        r += await touch(50, 24)
        r.append(panel.tabs.role)
    check("the corner button goes through the roles and presses nothing", r == [*roles[1:], roles[0]], str(r))
    panel.tabs.jump = lambda *_: None
    # Only ships without a mining or salvage job here: going to or from one also redraws the All list, and for up to
    # 0.8 s a short tap can be missed (see DEVELOPMENT.md).
    bridge.MOCK_SHIPS[:] = [s for s in ships if not any(s[1].lower() in t["ships"] for t in panel.buttons["tools"].values())]
    await asyncio.sleep(2)

    # A press may arrive late while a ship picture is being sent, but none may get lost.
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    want, late, slowest = [], 0, 0.0
    await send(t="page", n=0)
    await asyncio.sleep(0.5)
    got.clear()
    for _ in range(n):
        k = random.randrange(16)
        want.append(panel.buttons["flight"][k]["action"])
        start = time.time()
        for _ in range(2 if panel.buttons["flight"][k].get("confirm") else 1):
            await send(t="tap", x=68 + (k % 8) * 127, y=490 + (k // 8) * 71, ms=90)
            await asyncio.sleep(0.25 if panel.buttons["flight"][k].get("confirm") else 0)
        while len(got) < len(want) and time.time() - start < 3:
            await asyncio.sleep(0.01)
        if len(got) < len(want):
            print(f"      lost: {want[-1]} at press {len(want)}", flush=True)
            got.append(None)
        took = time.time() - start
        slowest, late = max(slowest, took), late + (took > 0.4)
        await asyncio.sleep(0.12)
    right = sum(a == b for a, b in zip(want, got))
    check(f"{n} presses", right == n, f"{right} right, {late} took over 0.4 s, slowest {slowest:.2f} s")
    for i in range(40):
        await send(t="page", n=i % 4)
        await asyncio.sleep(0.15)
    await asyncio.sleep(1)
    r = await touch(1000, 24)
    check("still answering after 40 quick page changes", panel.ready)
    check("the panel never restarted", len(hellos) == first, f"{len(hellos) - first} restarts")
    for j in jobs:
        j.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)
    print("ALL PASS" if not failed else f"{failed} FAILED")


asyncio.run(main())
sys.exit(bool(failed))
