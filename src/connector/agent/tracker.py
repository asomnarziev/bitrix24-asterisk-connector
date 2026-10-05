"""Turns raw Asterisk AMI events into protocol messages. Pure logic, no I/O."""

import re
import time
from dataclasses import dataclass, field

from connector.common.protocol import (
    AgentMessage,
    CallAnswered,
    CallEnded,
    CallRinging,
    CallStarted,
)


@dataclass
class _Call:
    direction: str
    started_at: float
    extensions: set[str] = field(default_factory=set)
    answered_at: float | None = None


class CallTracker:
    def __init__(self, internal_pattern: str = r"^\d{2,5}$") -> None:
        self._internal = re.compile(internal_pattern)
        self._calls: dict[str, _Call] = {}

    def is_internal(self, number: str) -> bool:
        return bool(number) and self._internal.match(number) is not None

    def handle(self, event: dict, now: float | None = None) -> list[AgentMessage]:
        now = time.time() if now is None else now
        name = event.get("Event")
        if name == "DialBegin":
            return self._dial_begin(event, now)
        if name == "DialEnd":
            return self._dial_end(event, now)
        if name == "Hangup":
            return self._hangup(event, now)
        return []

    def _dial_begin(self, e: dict, now: float) -> list[AgentMessage]:
        ref = e.get("Linkedid")
        if not ref:
            return []
        caller = e.get("CallerIDNum", "")
        dest = e.get("DestCallerIDNum") or e.get("DestExten", "")
        call = self._calls.get(ref)

        if call is None:
            if self.is_internal(caller) and not self.is_internal(dest):
                number = e.get("DestExten") or _dialstring_tail(e.get("DialString", ""))
                if not number:
                    return []
                self._calls[ref] = _Call("outbound", now, {caller})
                return [
                    CallStarted(
                        call_ref=ref,
                        direction="outbound",
                        extension=caller,
                        number=number,
                        started_at=now,
                    )
                ]
            if not self.is_internal(caller) and self.is_internal(dest):
                self._calls[ref] = _Call("inbound", now, {dest})
                return [
                    CallStarted(
                        call_ref=ref,
                        direction="inbound",
                        extension=dest,
                        number=caller,
                        started_at=now,
                    )
                ]
            return []

        if call.direction == "inbound" and self.is_internal(dest) and dest not in call.extensions:
            call.extensions.add(dest)
            return [CallRinging(call_ref=ref, extension=dest)]
        return []

    def _dial_end(self, e: dict, now: float) -> list[AgentMessage]:
        call = self._calls.get(e.get("Linkedid", ""))
        if call is None or call.answered_at is not None or e.get("DialStatus") != "ANSWER":
            return []
        call.answered_at = now
        if call.direction == "inbound":
            ext = e.get("DestCallerIDNum", "")
        else:
            ext = e.get("CallerIDNum", "")
        return [CallAnswered(call_ref=e["Linkedid"], extension=ext, answered_at=now)]

    def _hangup(self, e: dict, now: float) -> list[AgentMessage]:
        ref = e.get("Linkedid")
        # the channel whose Uniqueid equals Linkedid is the first leg; it is hung up last
        if not ref or e.get("Uniqueid") != ref:
            return []
        call = self._calls.pop(ref, None)
        if call is None:
            return []
        cause = e.get("Cause")
        return [
            CallEnded(
                call_ref=ref,
                ended_at=now,
                duration=int(now - call.started_at),
                billsec=int(now - call.answered_at) if call.answered_at else 0,
                answered=call.answered_at is not None,
                cause=int(cause) if cause not in (None, "") else None,
            )
        ]


def _dialstring_tail(dialstring: str) -> str:
    """'PJSIP/trunk/79001234567' or 'SIP/79001234567@trunk' -> the dialed number."""
    tail = dialstring.rsplit("/", 1)[-1]
    return tail.split("@", 1)[0]
