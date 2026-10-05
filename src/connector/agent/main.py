"""Runs next to FreePBX/Issabel: reads AMI events, talks to the cloud over WebSocket."""

import asyncio
import contextlib
import logging

import websockets
from panoramisk import Manager

from connector.agent.config import AgentSettings
from connector.agent.recordings import encode, find_recording
from connector.agent.tracker import CallTracker
from connector.common.protocol import CallEnded, Originate, RecordingReady

log = logging.getLogger("agent")


async def amain(settings: AgentSettings) -> None:
    outbox: asyncio.Queue = asyncio.Queue()
    tracker = CallTracker(settings.internal_ext_regex)

    manager = Manager(
        host=settings.ami_host,
        port=settings.ami_port,
        username=settings.ami_user,
        secret=settings.ami_secret,
        ping_delay=10,
        ping_interval=10,
        reconnect_timeout=5,
    )

    def on_event(_manager, event) -> None:
        for msg in tracker.handle(dict(event)):
            outbox.put_nowait(msg)
            if isinstance(msg, CallEnded) and msg.answered and settings.recordings_dir:
                asyncio.ensure_future(send_recording(msg.call_ref))

    async def send_recording(call_ref: str) -> None:
        path = await find_recording(settings.recordings_dir, call_ref)
        if path is None:
            log.warning("no recording found for %s", call_ref)
            return
        content = await asyncio.to_thread(encode, path, settings.max_recording_bytes)
        if content is None:
            log.warning("recording %s is too large, skipped", path.name)
            return
        outbox.put_nowait(
            RecordingReady(call_ref=call_ref, filename=path.name, content_b64=content)
        )

    async def originate(cmd: Originate) -> None:
        await manager.send_action(
            {
                "Action": "Originate",
                "Channel": settings.originate_channel.format(ext=cmd.extension),
                "Context": settings.originate_context,
                "Exten": cmd.number,
                "Priority": "1",
                "CallerID": cmd.extension,
                "Async": "true",
            }
        )

    manager.register_event("*", on_event)
    await manager.connect()
    try:
        await run_cloud_link(settings, outbox, originate)
    finally:
        manager.close()


async def run_cloud_link(settings: AgentSettings, outbox: asyncio.Queue, originate) -> None:
    url = f"{settings.cloud_ws_url}?member_id={settings.member_id}"
    headers = {"Authorization": f"Bearer {settings.token}"}
    delay = 1
    while True:
        try:
            async with websockets.connect(url, additional_headers=headers) as ws:
                log.info("connected to cloud")
                delay = 1
                sender = asyncio.create_task(_send_loop(ws, outbox))
                try:
                    async for raw in ws:
                        cmd = Originate.model_validate_json(raw)
                        await originate(cmd)
                finally:
                    sender.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await sender
        except (OSError, websockets.ConnectionClosed) as exc:
            log.warning("cloud link down (%s), retry in %ss", exc, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


async def _send_loop(ws, outbox: asyncio.Queue) -> None:
    while True:
        msg = await outbox.get()
        try:
            await ws.send(msg.model_dump_json())
        except Exception:
            outbox.put_nowait(msg)  # keep it for the next connection
            raise


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(amain(AgentSettings()))


if __name__ == "__main__":
    run()
