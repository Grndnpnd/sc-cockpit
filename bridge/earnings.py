"""Contracts and money. The telemetry sends only the contract you track and your balance, never that a contract is done or
what it paid. The game's log does say when one is accepted and how it ended, and names small awards; a payout shows as a
rise of the balance within a second or so (seen in the game 12-25). Everything here comes from those two.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

NOTICE = re.compile(rb'^<([\d\-T:.]+)Z> \[Notice\] <SHUDEvent_OnNotification> Added notification "(Contract (?:Accepted|Shared)|Awarded)[: ]+(.*?)(?:: )?" \[\d+\].*?MissionId: \[([\w-]+)\]')
ENDED = re.compile(rb"^<([\d\-T:.]+)Z> \[Notice\] <EndMission> .*?MissionId\[([\w-]+)\].*?CompletionType\[(\w+)\]")
WRECKED = re.compile(rb"^<([\d\-T:.]+)Z> \[Notice\] <Vehicle Destroyed> Vehicle '([^']+)' .*?class '([^']+)' \(owner .*?\[(\d+)\], driver .*?reason \[(\w+)\]")
ME = re.compile(rb"<AccountLoginCharacterStatus_Character> .*? geid (\d+) ")
HOW = {"Complete": "complete", "Fail": "failed", "Abandon": "dropped"}
PAID = (-3, 6)  # a payout comes this many seconds around the end of its contract
AWAY = 3600  # out of the game for longer than this: the next time is a new session
ENOUGH = 300  # seconds played before a rate per hour means anything


def seconds(stamp: bytes) -> float:
    return datetime.fromisoformat(stamp.decode()).replace(tzinfo=timezone.utc).timestamp()


class Contracts:
    """Reads the game's log, line by line."""

    def __init__(self):
        self.titles: dict[str, str] = {}
        self.events: list[dict] = []  # {"at", "what": accepted/complete/failed/dropped/award, "title" or "amount"}
        self.wrecks: list[tuple[float, str, str]] = []  # (when, ship, reason), only your own
        self.me = b""  # your number in the log

    def line(self, line: bytes) -> bool:
        if match := NOTICE.search(line):
            when, what, text, mission = match.groups()
            text, mission = re.sub(r"<[^>]*>", "", text.decode("utf-8", "replace")).strip(" :"), mission.decode()
            if what == b"Awarded":
                if not (amount := re.fullmatch(r"([\d,.]+) aUEC", text)):
                    return False
                self.events.append({"at": seconds(when), "what": "award", "amount": int(re.sub(r"\D", "", amount[1]))})
            else:
                new = mission not in self.titles  # the game says it again each time you wake up
                self.titles[mission] = text
                if new and what.endswith(b"Accepted"):
                    self.events.append({"at": seconds(when), "what": "accepted", "title": text})
                return new
        elif match := ENDED.search(line):
            when, mission, how = (part.decode() for part in match.groups())
            if how not in HOW or mission not in self.titles:
                return False
            self.events.append({"at": seconds(when.encode()), "what": HOW[how], "title": self.titles.pop(mission)})
        elif match := WRECKED.search(line):
            if match[4] != b"0" and match[4] == (self.me or match[4]):  # 0 is a ship without a player
                self.wrecks.append((seconds(match[1]), match[3].decode(), match[5].decode()))
        elif match := ME.search(line):
            self.me = match[1]
            return False
        else:
            return False
        return True


class Earnings:
    """What you made since you started playing. `file` None keeps nothing (the demo)."""

    def __init__(self, contracts: Contracts, file: Path | None = None):
        self.contracts, self.file, self.saved = contracts, file, 0.0
        self.version = 0
        self.watched = 0.0  # since when every change of the balance was seen
        self.reset(0)
        try:
            if file:
                self.__dict__.update({k: v for k, v in json.loads(file.read_text(encoding="utf-8")).items() if k in self.KEEP})
        except (OSError, ValueError, AttributeError):
            pass

    KEEP = ("who", "since", "last", "played", "earned", "spent", "rows")

    def reset(self, now: float) -> None:
        self.who, self.since, self.last = "", now, 0.0
        self.balance: int | None = None
        self.played, self.earned, self.spent = 0.0, 0, 0
        self.rows: list[list] = []  # [when, amount], newest last
        self.version += 1

    def update(self, who: str, balance: int | None, now: float) -> None:
        """Call it often while you are in the game."""
        if not balance or not who:  # 0 while the game loads
            return
        if who != self.who or now - self.last > AWAY:
            self.reset(now)
            self.who = who
        if self.balance is not None and balance != self.balance:
            change = balance - self.balance
            self.rows.append([now, change])
            del self.rows[:-500]
            if change > 0:
                self.earned += change
            else:
                self.spent -= change
            self.version += 1
        self.balance = balance
        if now - self.last > 5:
            self.watched = now
        else:
            self.played += max(0.0, now - self.last)
        self.last = now
        if self.file and now - self.saved > 30:
            self.save(now)

    def save(self, now: float) -> None:
        self.saved = now
        try:
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps({k: getattr(self, k) for k in self.KEEP}), encoding="utf-8")
            new.replace(self.file)
        except OSError:
            pass

    def why(self, at: float, change: int) -> tuple[str, str]:
        """(kind, name) of one change of the balance."""
        if change < 0:
            return "spent", "Spent"
        for e in reversed(self.contracts.events):  # first, as an award can fall right beside a payout
            if e["what"] == "award" and e["amount"] == change and abs(at - e["at"]) < 4:
                return "award", "Award"
        for e in reversed(self.contracts.events):
            if e["what"] == "complete" and PAID[0] <= at - e["at"] <= PAID[1]:
                return "contract", e["title"]
        return "other", "Other income"

    def paid(self, event: dict) -> int:
        """What a finished contract paid."""
        return sum(change for at, change in self.rows if change > 0 and PAID[0] <= at - event["at"] <= PAID[1]
                   and self.why(at, change) == ("contract", event["title"]))

    def per_hour(self, amount: int) -> int | None:
        return round(amount / self.played * 3600) if self.played >= ENOUGH else None

    def lines(self) -> list[tuple[float, str]]:
        """For the list of events: (when, text)."""
        out: list[tuple[float, str]] = []
        awards = [0, 0]  # several in a row are one line
        for e in self.contracts.events[-30:]:
            if e["what"] == "award":
                if awards[0]:
                    out.pop()
                awards = [awards[0] + 1, awards[1] + e["amount"]]
                out.append((e["at"], f"award +{awards[1]:,}" if awards[0] == 1 else f"{awards[0]} awards +{awards[1]:,}"))
                continue
            awards = [0, 0]
            money = self.paid(e) if e["what"] == "complete" else 0
            unpaid = e["what"] == "complete" and not money and e["at"] > self.watched and self.last - e["at"] > PAID[1]
            out.append((e["at"], f"{e['what']}{f' +{money:,}' if money else ', no pay seen' if unpaid else ''}: {e['title']}"))
        return out

    def summary(self) -> dict:
        return {"earned": self.earned, "spent": self.spent, "played": self.played, "per_hour": self.per_hour(self.earned),
                "net_per_hour": self.per_hour(self.earned - self.spent), "lines": self.lines(), "finished": self.finished()}

    def finished(self) -> dict | None:
        """The last contract you completed, and what it paid."""
        last = next((e for e in reversed(self.contracts.events) if e["what"] == "complete"), None)
        return last and {"at": last["at"], "title": last["title"], "paid": self.paid(last)}

    def details(self, count: int = 9) -> dict:
        """For the page behind the money card."""
        sums: dict[str, list[int]] = {}
        latest: list[list] = []  # [when, what, amount, how many]; the same thing again and again is one line
        for at, change in self.rows:
            kind, what = self.why(at, change)
            if latest and kind != "contract" and latest[-1][1] == what:
                latest[-1] = [at, what, latest[-1][2] + change, latest[-1][3] + 1]
            else:
                latest.append([at, what, change, 1])
            n = sums.setdefault(kind, [0, 0])
            n[0] += 1
            n[1] += change
        return {"rows": latest[:-count - 1:-1],
                "sums": {k: sums.get(k, [0, 0]) for k in ("contract", "award", "other", "spent")}}
