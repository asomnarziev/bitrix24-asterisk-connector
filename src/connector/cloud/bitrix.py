"""Minimal Bitrix24 REST client with OAuth token refresh."""

import time

import httpx

from connector.cloud.config import CloudSettings
from connector.cloud.store import Portal, Store

OAUTH_URL = "https://oauth.bitrix.info/oauth/token/"


class BitrixError(Exception):
    def __init__(self, error: str, description: str = "") -> None:
        super().__init__(f"{error}: {description}")
        self.error = error


class BitrixClient:
    def __init__(
        self, store: Store, settings: CloudSettings, http: httpx.AsyncClient | None = None
    ) -> None:
        self.store = store
        self.settings = settings
        self.http = http or httpx.AsyncClient(timeout=30)

    async def call(self, member_id: str, method: str, params: dict | None = None) -> dict:
        portal = self.store.get_portal(member_id)
        if portal is None:
            raise BitrixError("unknown_portal", member_id)
        if portal.expires_at - 60 < time.time():
            portal = await self.refresh(portal)
        try:
            return await self._post(portal, method, params)
        except BitrixError as exc:
            if exc.error != "expired_token":
                raise
        portal = await self.refresh(portal)
        return await self._post(portal, method, params)

    async def _post(self, portal: Portal, method: str, params: dict | None) -> dict:
        resp = await self.http.post(
            f"{portal.client_endpoint}{method}.json",
            json={**(params or {}), "auth": portal.access_token},
        )
        body = resp.json()
        if "error" in body:
            raise BitrixError(body["error"], body.get("error_description", ""))
        return body

    async def refresh(self, portal: Portal) -> Portal:
        resp = await self.http.get(
            OAUTH_URL,
            params={
                "grant_type": "refresh_token",
                "client_id": self.settings.bitrix_client_id,
                "client_secret": self.settings.bitrix_client_secret,
                "refresh_token": portal.refresh_token,
            },
        )
        body = resp.json()
        if "error" in body:
            raise BitrixError(body["error"], body.get("error_description", ""))
        portal.access_token = body["access_token"]
        portal.refresh_token = body["refresh_token"]
        portal.expires_at = time.time() + int(body.get("expires_in", 3600))
        portal.client_endpoint = body.get("client_endpoint", portal.client_endpoint)
        return self.store.save_portal(portal)
