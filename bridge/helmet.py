"""Whether your helmet is on. The telemetry does not say, but the game's log notes every item you put on or move.

What the log shows (LIVE 5.0.205):
- At every spawn it lists what you wear, body first. So a new body means no helmet until one is listed.
- A helmet that lands on Armor_Helmet is on. The same item in a hand or on the belt hook is off.
- The neck seal is refitted at each helmet change. If it moves and no helmet did, the helmet went somewhere the
  log did not say, so the answer is "not sure" rather than a wrong "on".
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

LINE = re.compile(rb"<([\d\-T:.]+)Z> \[Notice\] <AttachmentReceived> Player\[([^\]]*)\] Attachment\[[^,\]]*, ([^,\]]*), "
                  rb"(\d+)\] Status\[\w*\] Port\[([^\]]*)\]")
ON, OFF, NOT_SURE = "on", "off", ""


class HelmetLog:
    def __init__(self, log: Path | None):
        self.log, self.at, self.rest = log, 0, b""
        self.players: dict[str, dict] = {}
        self.readers: list = []  # others who want the log: called with each line, True if it was news

    def poll(self) -> bool:
        """Read what the game added since last time. True if there was any news."""
        if not self.log:
            return False
        try:
            if self.log.stat().st_size < self.at:  # the game was restarted: a new log
                self.at, self.rest, self.players = 0, b"", {}
            with self.log.open("rb") as fh:
                fh.seek(self.at)
                new = fh.read()
        except OSError:
            return False
        self.at += len(new)
        *lines, self.rest = (self.rest + new).split(b"\n")
        return any([self.line(line) if b"<AttachmentReceived>" in line else any([read(line) for read in self.readers]) for line in lines])

    def line(self, line: bytes) -> bool:
        match = LINE.search(line)
        if not match:
            return False
        when, player, _, item, port = (part.decode("utf-8", "replace") for part in match.groups())
        when = datetime.fromisoformat(when).timestamp()
        me = self.players.setdefault(player, {"state": NOT_SURE, "item": "", "moved": 0.0})
        if port == "Body_ItemPort":
            me.update(state=OFF, item="", moved=when)
        elif port == "Armor_Helmet":
            me.update(state=ON, item=item, moved=when)
        elif item == me["item"] or port == "helmethook_attach":
            me.update(state=OFF, item=item, moved=when)
        elif port == "universal_necksock" and when - me["moved"] > 1 and me["state"] == ON:
            me["state"] = NOT_SURE
        return True

    def died(self) -> None:
        for me in self.players.values():
            me["state"] = NOT_SURE

    def state(self, player: str) -> str:
        return self.players.get(player, {}).get("state", NOT_SURE)
