import hashlib
import hmac
import html
import logging
import secrets
import time

import uvicorn
from fastapi import FastAPI, Form, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import ValidationError

from connector.cloud.bitrix import BitrixClient
from connector.cloud.config import CloudSettings
from connector.cloud.hub import AgentHub
from connector.cloud.service import CallService
from connector.cloud.store import Portal, Store
from connector.common.protocol import agent_message_adapter

log = logging.getLogger("cloud")

INSTALL_FINISH_HTML = """<head><script src="//api.bitrix24.tech/api/v1/"></script></head>
<body><script>BX24.init(function(){BX24.installFinish();});</script>Installed.</body>"""


def portal_key(settings: CloudSettings, member_id: str) -> str:
    return hmac.new(settings.secret_key.encode(), member_id.encode(), hashlib.sha256).hexdigest()


def create_app(settings: CloudSettings | None = None) -> FastAPI:
    settings = settings or CloudSettings()
    store = Store(settings.database_path)
    bitrix = BitrixClient(store, settings)
    hub = AgentHub()
    service = CallService(bitrix, store, settings.line_number)
    app = FastAPI(title="Bitrix24 Asterisk connector")

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"ok": True}

    @app.post("/bitrix/install", response_class=HTMLResponse)
    async def install(
        request: Request,
        AUTH_ID: str = Form(),
        REFRESH_ID: str = Form(),
        member_id: str = Form(),
        AUTH_EXPIRES: int = Form(3600),
    ) -> str:
        domain = request.query_params.get("DOMAIN", "")
        if not domain:
            raise HTTPException(400, "DOMAIN is missing")
        store.save_portal(
            Portal(
                member_id=member_id,
                domain=domain,
                client_endpoint=f"https://{domain}/rest/",
                access_token=AUTH_ID,
                refresh_token=REFRESH_ID,
                expires_at=time.time() + AUTH_EXPIRES,
                agent_token="",
            )
        )
        handler = f"{settings.public_url}/bitrix/events?key={portal_key(settings, member_id)}"
        await bitrix.call(
            member_id,
            "telephony.externalLine.add",
            {"NUMBER": settings.line_number, "NAME": "PBX (FreePBX/Issabel)"},
        )
        await bitrix.call(
            member_id, "event.bind", {"event": "ONEXTERNALCALLSTART", "handler": handler}
        )
        return INSTALL_FINISH_HTML

    @app.post("/bitrix/app", response_class=HTMLResponse)
    async def app_page(request: Request, member_id: str = Form(), AUTH_ID: str = Form()) -> str:
        """Settings page opened inside Bitrix24: shows agent credentials and extension mapping."""
        portal = await _admin_portal(member_id, AUTH_ID)
        rows = "".join(
            f"<li>{html.escape(ext)} &rarr; user {uid}</li>"
            for ext, uid in store.list_extensions(member_id).items()
        )
        return (
            f"<h3>PBX agent</h3><p>member_id: <code>{html.escape(portal.member_id)}</code><br>"
            f"token: <code>{html.escape(portal.agent_token)}</code><br>"
            f"status: {'online' if hub.is_online(member_id) else 'offline'}</p>"
            f"<h3>Extensions</h3><ul>{rows}</ul>"
        )

    async def _admin_portal(member_id: str, auth_id: str) -> Portal:
        """Only Bitrix24 administrators may see credentials or change mappings."""
        portal = store.get_portal(member_id)
        if portal is None:
            raise HTTPException(404, "portal not found")
        try:
            r = await bitrix.http.post(
                f"{portal.client_endpoint}user.admin.json", json={"auth": auth_id}
            )
            ok = r.json().get("result") is True
        except Exception:  # network or JSON failure
            ok = False
        if not ok:
            raise HTTPException(403, "administrator access required")
        return portal

    @app.post("/api/extensions")
    async def set_extension(
        member_id: str = Form(),
        AUTH_ID: str = Form(),
        extension: str = Form(),
        user_id: int = Form(),
    ) -> dict:
        await _admin_portal(member_id, AUTH_ID)
        store.set_extension(member_id, extension, user_id)
        return {"ok": True}

    @app.post("/bitrix/events")
    async def events(request: Request, key: str = "") -> dict:
        form = await request.form()
        member_id = str(form.get("auth[member_id]", ""))
        if not member_id or not secrets.compare_digest(key, portal_key(settings, member_id)):
            raise HTTPException(403, "bad key")
        if form.get("event") == "ONEXTERNALCALLSTART":
            user_id = int(form.get("data[USER_ID]", 0))
            number = str(form.get("data[PHONE_NUMBER]", ""))
            extension = store.get_extension(member_id, user_id)
            if extension and number:
                if not await hub.originate(member_id, extension, number):
                    log.warning("agent for %s is offline, cannot place call", member_id)
        return {"ok": True}

    @app.websocket("/agent/ws")
    async def agent_ws(ws: WebSocket, member_id: str) -> None:
        portal = store.get_portal(member_id)
        auth = ws.headers.get("authorization", "")
        expected = f"Bearer {portal.agent_token}" if portal else ""
        if not portal or not secrets.compare_digest(auth, expected):
            await ws.close(code=4401)
            return
        await ws.accept()
        await hub.register(member_id, ws)
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = agent_message_adapter.validate_json(raw)
                except ValidationError:
                    log.warning("invalid message from agent %s", member_id)
                    continue
                await service.handle(member_id, msg)
        except WebSocketDisconnect:
            pass
        finally:
            hub.unregister(member_id, ws)

    return app


def run() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = CloudSettings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()
