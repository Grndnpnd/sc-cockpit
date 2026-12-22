"""Capture what the running game's telemetry API actually serves.

Saves into captures/<time>/:
  actions.json   ListTriggerableActions (names, categories, holdable)
  frames.jsonl   every TelemetryStream frame for --seconds, one JSON per line
  summary.json   frame rate, which sections each frame carries, how often
                 each section changes, the response metadata, any errors

Read-only: it never triggers an action. The passphrase is read the same way
the bridge reads it and is never printed or saved.

    .venv\\Scripts\\python.exe tools\\capture.py [--seconds 30] [--game 127.0.0.1:2942]
"""

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

import grpc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
import sc_telemetry_pb2 as pb  # noqa: E402
import sc_telemetry_pb2_grpc as pbg  # noqa: E402
import game_files  # noqa: E402
from bridge import SECTIONS, read_passphrase, to_dict  # noqa: E402

ALL = ("header",) + SECTIONS + ("events",)


def rpc_error(err: grpc.aio.AioRpcError) -> str:
    return f"{err.code().name}: {err.details() or ''}"


async def capture(address: str, profile: str, seconds: float, out: Path) -> dict:
    passphrase = read_passphrase(profile)
    metadata = [("authorization", f"Bearer {passphrase}")] if passphrase else []
    summary: dict = {
        "address": address,
        "passphrase_found": bool(passphrase),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "errors": [],
    }
    async with grpc.aio.insecure_channel(address) as channel:
        stub = pbg.GameTelemetryServiceStub(channel)

        try:
            reply = await stub.ListTriggerableActions(
                pb.ListTriggerableActionsRequest(), metadata=metadata, timeout=5)
            actions = [to_dict(a) for a in reply.actions]
            (out / "actions.json").write_text(json.dumps(actions, indent=1), encoding="utf-8")
            summary["actions"] = {
                "count": len(actions),
                "holdable": sorted(a["action_name"] for a in actions if a.get("holdable")),
                "by_category": dict(Counter(a.get("category", "") for a in actions)),
            }
        except grpc.aio.AioRpcError as err:
            summary["errors"].append("ListTriggerableActions " + rpc_error(err))

        present, changed = Counter(), Counter()
        last: dict = {}
        frames, t0, t_first = 0, time.monotonic(), None
        try:
            stream = stub.TelemetryStream(pb.TelemetryStreamRequest(), metadata=metadata)
            summary["initial_metadata"] = [list(kv) for kv in (await stream.initial_metadata() or [])]
            with (out / "frames.jsonl").open("w", encoding="utf-8") as fh:
                async for frame in stream:
                    now = time.monotonic()
                    t_first = t_first or now
                    frames += 1
                    row = {"t": round(now - t0, 4)}
                    for name in ALL:
                        if frame.HasField(name):
                            present[name] += 1
                            data = to_dict(getattr(frame, name))
                            row[name] = data
                            if name not in ("header",) and data != last.get(name):
                                changed[name] += 1
                                last[name] = data
                    fh.write(json.dumps(row, separators=(",", ":")) + "\n")
                    if now - t0 > seconds:
                        break
            stream.cancel()
        except grpc.aio.AioRpcError as err:
            if err.code() != grpc.StatusCode.CANCELLED:
                summary["errors"].append("TelemetryStream " + rpc_error(err))

    span = (time.monotonic() - t_first) if t_first else 0
    summary["frames"] = {
        "count": frames,
        "seconds": round(span, 2),
        "per_second": round(frames / span, 2) if span else 0,
        "section_present_in": {k: present[k] for k in ALL},
        "section_changed": {k: changed[k] for k in ALL if k != "header"},
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", default="127.0.0.1:2942")
    parser.add_argument("--profile", default=game_files.profile())
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--label", default="", help="added to the folder name, e.g. menu or ship")
    args = parser.parse_args()

    name = time.strftime("%Y%m%d-%H%M%S") + (f"-{args.label}" if args.label else "")
    out = ROOT / "captures" / name
    out.mkdir(parents=True, exist_ok=True)
    summary = asyncio.run(capture(args.game, args.profile, args.seconds, out))
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print(f"\nSaved in {out}")


if __name__ == "__main__":
    main()
