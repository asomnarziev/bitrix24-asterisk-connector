import asyncio

from fastapi import WebSocket

from connector.common.protocol import Originate


class AgentHub:
    """Tracks the live WebSocket of each portal's PBX agent."""

    def __init__(self) -> None:
        self._agents: dict[str, WebSocket] = {}
        self._lock = asyncio.Lock()

    async def register(self, member_id: str, ws: WebSocket) -> None:
        async with self._lock:
            old = self._agents.get(member_id)
            self._agents[member_id] = ws
        if old is not None:
            await old.close(code=4000)  # a newer agent replaced it

    def unregister(self, member_id: str, ws: WebSocket) -> None:
        if self._agents.get(member_id) is ws:
            del self._agents[member_id]

    def is_online(self, member_id: str) -> bool:
        return member_id in self._agents

    async def originate(self, member_id: str, extension: str, number: str) -> bool:
        ws = self._agents.get(member_id)
        if ws is None:
            return False
        await ws.send_text(Originate(extension=extension, number=number).model_dump_json())
        return True
