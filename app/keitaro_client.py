from __future__ import annotations

from typing import Any

import httpx

from app.config import Settings, get_settings


class KeitaroApiError(Exception):
    """Raised when Keitaro Admin API returns an error or is unreachable."""

    def __init__(self, message: str, status_code: int = 502, detail: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.detail = detail


class KeitaroClient:
    """Thin HTTP client around Keitaro Admin API v1."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._external_client = client

    def _build_client(self) -> httpx.Client:
        if not self.settings.keitaro_api_key:
            raise KeitaroApiError(
                "KEITARO_API_KEY is not configured. Set it in your .env file.",
                status_code=500,
            )
        return httpx.Client(
            base_url=self.settings.keitaro_api_url,
            headers={
                "Api-Key": self.settings.keitaro_api_key,
                "User-Agent": "KeitaroWrapper/1.0",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=self.settings.keitaro_timeout_seconds,
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            if self._external_client is not None:
                response = self._external_client.request(method, path, **kwargs)
            else:
                with self._build_client() as client:
                    response = client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise KeitaroApiError(
                f"Failed to connect to Keitaro API ({method} {path}): {exc}",
                status_code=502,
            ) from exc

        if response.status_code >= 400:
            detail: Any
            try:
                detail = response.json()
            except ValueError:
                detail = response.text
            msg = f"Keitaro API error {response.status_code} on {method} {path}"
            if isinstance(detail, dict):
                err_msg = detail.get("message") or detail.get("error") or detail.get("detail")
                if err_msg:
                    msg = f"{msg}: {err_msg}"
            raise KeitaroApiError(msg, status_code=response.status_code, detail=detail)

        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise KeitaroApiError(
                f"Invalid JSON returned by Keitaro API on {method} {path}",
                status_code=502,
                detail=response.text[:500],
            ) from exc

    # --- Read-only catalogs ---

    def get_domains(self) -> list[dict[str, Any]]:
        return self._request("GET", "/domains") or []

    def get_groups(self, group_type: str = "campaigns") -> list[dict[str, Any]]:
        return self._request("GET", "/groups", params={"type": group_type}) or []

    def get_traffic_sources(self) -> list[dict[str, Any]]:
        return self._request("GET", "/traffic_sources") or []

    def get_offers(self) -> list[dict[str, Any]]:
        return self._request("GET", "/offers") or []

    def get_offer(self, offer_id: int) -> dict[str, Any]:
        return self._request("GET", f"/offers/{offer_id}")

    # --- Campaigns ---

    def list_campaigns(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        return self._request("GET", "/campaigns", params={"limit": limit, "offset": offset}) or []

    def get_campaign(self, campaign_id: int) -> dict[str, Any]:
        return self._request("GET", f"/campaigns/{campaign_id}")

    def create_campaign(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/campaigns", json=payload)

    def update_campaign(self, campaign_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", f"/campaigns/{campaign_id}", json=payload)

    def delete_campaign(self, campaign_id: int) -> Any:
        return self._request("DELETE", f"/campaigns/{campaign_id}")

    # --- Streams ---

    def get_campaign_streams(self, campaign_id: int) -> list[dict[str, Any]]:
        return self._request("GET", f"/campaigns/{campaign_id}/streams") or []

    def get_stream(self, stream_id: int) -> dict[str, Any]:
        return self._request("GET", f"/streams/{stream_id}")

    def create_stream(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/streams", json=payload)

    def update_stream(self, stream_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PUT", f"/streams/{stream_id}", json=payload)
