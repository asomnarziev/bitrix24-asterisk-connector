import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from connector.cloud.app import create_app, portal_key
from connector.cloud.config import CloudSettings


@pytest.fixture
def env(tmp_path):
    settings = CloudSettings(
        public_url="https://c.example",
        bitrix_client_id="id",
        bitrix_client_secret="s",
        secret_key="k",
        database_path=str(tmp_path / "t.db"),
    )
    app = create_app(settings)
    return settings, app


def test_events_rejects_bad_key(env):
    _, app = env
    r = TestClient(app).post("/bitrix/events?key=nope", data={"auth[member_id]": "m1"})
    assert r.status_code == 403


def test_events_accepts_signed_key(env):
    settings, app = env
    key = portal_key(settings, "m1")
    r = TestClient(app).post(
        f"/bitrix/events?key={key}",
        data={
            "auth[member_id]": "m1",
            "event": "ONEXTERNALCALLSTART",
            "data[USER_ID]": "7",
            "data[PHONE_NUMBER]": "123",
        },
    )
    assert r.status_code == 200


def test_agent_ws_requires_token(env):
    _, app = env
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/agent/ws?member_id=m1"):
        pass
