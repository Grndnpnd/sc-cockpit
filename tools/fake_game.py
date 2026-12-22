"""A stand-in for the game's telemetry gRPC server, for testing without the game.

Serves GameTelemetryService on 127.0.0.1:2943 (one above the game's port) with
the bridge's mock frames, and requires 'authorization: Bearer <passphrase>'
like the real game (passphrase "test-pass" unless --passphrase is given).

    .venv\\Scripts\\python.exe tools\\fake_game.py
    set SC_TELEMETRY_PASSPHRASE=test-pass
    .venv\\Scripts\\python.exe tools\\capture.py --game 127.0.0.1:2943 --seconds 5
"""

import argparse
import asyncio
import sys
from pathlib import Path

import grpc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
import sc_telemetry_pb2 as pb  # noqa: E402
import sc_telemetry_pb2_grpc as pbg  # noqa: E402
import bridge  # noqa: E402


class FrameHub(bridge.Hub):
    """The bridge's Hub, but frames go out to gRPC subscribers."""

    def __init__(self):
        super().__init__(mock=True)
        self.subscribers: set[asyncio.Queue] = set()

    def apply(self, frame):
        for queue in self.subscribers:
            if queue.qsize() < 50:
                queue.put_nowait(frame)


class Service(pbg.GameTelemetryServiceServicer):
    def __init__(self, hub: FrameHub, passphrase: str):
        self.hub, self.passphrase = hub, passphrase

    async def _auth(self, context):
        md = dict(context.invocation_metadata())
        if md.get("authorization") != f"Bearer {self.passphrase}":
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED,
                "Missing or wrong telemetry passphrase. Send 'authorization: Bearer <passphrase>'.",
            )

    async def TelemetryStream(self, request, context):
        await self._auth(context)
        queue: asyncio.Queue = asyncio.Queue()
        self.hub.subscribers.add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self.hub.subscribers.discard(queue)

    async def ListTriggerableActions(self, request, context):
        await self._auth(context)
        reply = pb.ListTriggerableActionsResponse()
        for a in bridge.MOCK_ACTIONS:
            reply.actions.add(action_name=a["action_name"], category=a["category"],
                              holdable=a["action_name"] == "v_toggle_qdrive_engagement")
        return reply

    async def TriggerGameAction(self, request, context):
        await self._auth(context)
        result = bridge.mock_trigger(self.hub, request.action_name, request.hold_ms)
        status = getattr(pb, "TRIGGER_GAME_ACTION_STATUS_" + result["status"])
        return pb.TriggerGameActionResponse(status=status, message=result["message"])


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=2943)
    parser.add_argument("--passphrase", default="test-pass")
    args = parser.parse_args()
    hub = FrameHub()
    server = grpc.aio.server()
    pbg.add_GameTelemetryServiceServicer_to_server(Service(hub, args.passphrase), server)
    server.add_insecure_port(f"127.0.0.1:{args.port}")
    await server.start()
    print(f"[fake game] on 127.0.0.1:{args.port}", flush=True)
    await asyncio.gather(bridge.mock_loop(hub), server.wait_for_termination())


if __name__ == "__main__":
    asyncio.run(main())
