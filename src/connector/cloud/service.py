"""Maps PBX call messages to Bitrix24 telephony REST calls."""

import logging
from datetime import datetime

from connector.cloud.bitrix import BitrixClient, BitrixError
from connector.cloud.store import CallRecord, Store
from connector.common.protocol import (
    AgentMessage,
    CallAnswered,
    CallEnded,
    CallRinging,
    CallStarted,
    RecordingReady,
)

log = logging.getLogger("service")

TYPE_OUTBOUND, TYPE_INBOUND = 1, 2

# Q.931 hangup cause -> Bitrix24 status code
_CAUSE_TO_STATUS = {1: "404", 17: "486", 19: "304", 18: "304", 21: "603", 34: "503", 38: "503"}


def status_code(msg: CallEnded) -> str:
    if msg.answered:
        return "200"
    return _CAUSE_TO_STATUS.get(msg.cause or 0, "304")


class CallService:
    def __init__(self, bitrix: BitrixClient, store: Store, line_number: str) -> None:
        self.bitrix = bitrix
        self.store = store
        self.line_number = line_number

    async def handle(self, member_id: str, msg: AgentMessage) -> None:
        try:
            if isinstance(msg, CallStarted):
                await self._started(member_id, msg)
            elif isinstance(msg, CallRinging):
                await self._ringing(member_id, msg)
            elif isinstance(msg, CallAnswered):
                self._answered(member_id, msg)
            elif isinstance(msg, CallEnded):
                await self._ended(member_id, msg)
            elif isinstance(msg, RecordingReady):
                await self._recording(member_id, msg)
        except BitrixError:
            log.exception("bitrix call failed for %s", msg.type)

    async def _started(self, member_id: str, msg: CallStarted) -> None:
        user_id = self.store.get_user_id(member_id, msg.extension)
        if user_id is None:
            log.warning("extension %s is not mapped to a Bitrix24 user", msg.extension)
            return
        result = await self.bitrix.call(
            member_id,
            "telephony.externalcall.register",
            {
                "USER_PHONE_INNER": msg.extension,
                "USER_ID": user_id,
                "PHONE_NUMBER": msg.number,
                "CALL_START_DATE": datetime.fromtimestamp(msg.started_at).astimezone().isoformat(),
                "CRM_CREATE": 1,
                "CRM_SOURCE": "CALL",
                "LINE_NUMBER": self.line_number,
                "SHOW": 1,
                "TYPE": TYPE_INBOUND if msg.direction == "inbound" else TYPE_OUTBOUND,
            },
        )
        self.store.save_call(
            CallRecord(member_id, msg.call_ref, result["result"]["CALL_ID"], user_id)
        )

    async def _ringing(self, member_id: str, msg: CallRinging) -> None:
        call = self.store.get_call(member_id, msg.call_ref)
        user_id = self.store.get_user_id(member_id, msg.extension)
        if call and user_id:
            await self.bitrix.call(
                member_id,
                "telephony.externalcall.show",
                {"CALL_ID": call.bitrix_call_id, "USER_ID": user_id},
            )

    def _answered(self, member_id: str, msg: CallAnswered) -> None:
        call = self.store.get_call(member_id, msg.call_ref)
        user_id = self.store.get_user_id(member_id, msg.extension)
        if call and user_id and user_id != call.user_id:
            call.user_id = user_id  # finish the call on behalf of whoever picked up
            self.store.save_call(call)

    async def _ended(self, member_id: str, msg: CallEnded) -> None:
        call = self.store.get_call(member_id, msg.call_ref)
        if call is None:
            return
        await self.bitrix.call(
            member_id,
            "telephony.externalcall.finish",
            {
                "CALL_ID": call.bitrix_call_id,
                "USER_ID": call.user_id,
                "DURATION": msg.billsec,
                "STATUS_CODE": status_code(msg),
                "ADD_TO_CHAT": 1,
            },
        )

    async def _recording(self, member_id: str, msg: RecordingReady) -> None:
        call = self.store.get_call(member_id, msg.call_ref)
        if call is None:
            return
        await self.bitrix.call(
            member_id,
            "telephony.externalcall.attachRecord",
            {
                "CALL_ID": call.bitrix_call_id,
                "FILENAME": msg.filename,
                "FILE_CONTENT": msg.content_b64,
            },
        )
