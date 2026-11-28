from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.dependencies import get_kt_client
from app.keitaro_client import KeitaroApiError
from app.main import app
from app.services.catalog_service import invalidate_catalog_cache


class InMemoryFakeKeitaroClient:
    """In-memory mock mimicking Keitaro Admin API v1 emulator behavior."""

    def __init__(self, fail_second_stream: bool = False) -> None:
        self.fail_second_stream = fail_second_stream
        self.next_campaign_id = 100
        self.next_stream_id = 500
        self.next_stream_offer_id = 1000
        self.domains = [{"id": 1813, "name": "kt-emulator.test", "state": "active"}]
        self.groups = [{"id": 10332, "name": "FORTESTS", "type": "campaigns"}]
        self.traffic_sources = [{"id": 836, "name": "FORTESTS", "state": "active"}]
        self.offers = [
            {"id": 18001, "name": "18001 Detoxin", "country": ["CL"], "payout_value": 30.0, "payout_currency": "USD", "payout_type": "CPA", "state": "active"},
            {"id": 18002, "name": "18002 Fungiclean", "country": ["TH"], "payout_value": 25.0, "payout_currency": "USD", "payout_type": "CPA", "state": "active"},
            {"id": 18003, "name": "18003 Slimora", "country": ["CO"], "payout_value": 20.0, "payout_currency": "USD", "payout_type": "CPA", "state": "active"},
            {"id": 18004, "name": "18004 Hepatix", "country": ["DE"], "payout_value": 35.0, "payout_currency": "USD", "payout_type": "CPA", "state": "active"},
        ]
        self.campaigns: dict[int, dict[str, Any]] = {}
        self.streams_by_campaign: dict[int, list[dict[str, Any]]] = {}
        self.deleted_campaigns: list[int] = []
        self.put_calls: list[tuple[int, dict[str, Any]]] = []

    def get_domains(self) -> list[dict[str, Any]]:
        return self.domains

    def get_groups(self, group_type: str = "campaigns") -> list[dict[str, Any]]:
        return self.groups

    def get_traffic_sources(self) -> list[dict[str, Any]]:
        return self.traffic_sources

    def get_offers(self) -> list[dict[str, Any]]:
        return self.offers

    def get_offer(self, offer_id: int) -> dict[str, Any]:
        for o in self.offers:
            if o["id"] == offer_id:
                return o
        raise KeitaroApiError(f"Offer {offer_id} not found", status_code=404)

    def list_campaigns(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        items = sorted(self.campaigns.values(), key=lambda c: c["id"], reverse=True)
        return items[offset : offset + limit]

    def get_campaign(self, campaign_id: int) -> dict[str, Any]:
        if campaign_id not in self.campaigns:
            raise KeitaroApiError(f"Campaign {campaign_id} not found", status_code=404)
        return self.campaigns[campaign_id]

    def create_campaign(self, payload: dict[str, Any]) -> dict[str, Any]:
        cid = self.next_campaign_id
        self.next_campaign_id += 1
        record = {
            "id": cid,
            "alias": f"alias{cid}",
            "name": payload["name"],
            "type": payload.get("type", "position"),
            "state": payload.get("state", "active"),
            "domain_id": payload.get("domain_id"),
            "domain": "https://kt-emulator.test/",
            "group_id": payload.get("group_id"),
            "group": "FORTESTS",
            "traffic_source_id": payload.get("traffic_source_id"),
            "cost_type": payload.get("cost_type", "CPC"),
            "cost_value": payload.get("cost_value", 0),
            "cost_currency": payload.get("cost_currency", "USD"),
            "cost_auto": payload.get("cost_auto", True),
        }
        self.campaigns[cid] = record
        self.streams_by_campaign[cid] = []
        return record

    def delete_campaign(self, campaign_id: int) -> dict[str, Any]:
        self.deleted_campaigns.append(campaign_id)
        camp = self.campaigns.pop(campaign_id, None)
        self.streams_by_campaign.pop(campaign_id, None)
        if camp is None:
            raise KeitaroApiError(f"Campaign {campaign_id} not found", status_code=404)
        return {**camp, "state": "deleted"}

    def get_campaign_streams(self, campaign_id: int) -> list[dict[str, Any]]:
        if campaign_id not in self.campaigns:
            raise KeitaroApiError(f"Campaign {campaign_id} not found", status_code=404)
        return sorted(self.streams_by_campaign[campaign_id], key=lambda s: s["position"])

    def create_stream(self, payload: dict[str, Any]) -> dict[str, Any]:
        cid = int(payload["campaign_id"])
        existing = self.streams_by_campaign.get(cid, [])
        if self.fail_second_stream and len(existing) >= 1:
            raise KeitaroApiError("Simulated stream failure", status_code=400)

        sid = self.next_stream_id
        self.next_stream_id += 1
        offers_out = []
        for o in payload.get("offers") or []:
            so_id = self.next_stream_offer_id
            self.next_stream_offer_id += 1
            offers_out.append(
                {
                    "id": so_id,
                    "stream_id": sid,
                    "offer_id": int(o["offer_id"]),
                    "share": int(o["share"]),
                    "state": o.get("state", "active"),
                }
            )
        stream = {
            "id": sid,
            "campaign_id": cid,
            "name": payload["name"],
            "position": payload.get("position", len(existing) + 1),
            "type": payload.get("type", "regular"),
            "schema": payload.get("schema", "landings"),
            "action_type": payload.get("action_type"),
            "action_payload": payload.get("action_payload"),
            "filters": payload.get("filters") or [],
            "state": payload.get("state", "active"),
            "offers": offers_out,
        }
        self.streams_by_campaign[cid].append(stream)
        return stream

    def update_stream(self, stream_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        self.put_calls.append((stream_id, payload))
        for streams in self.streams_by_campaign.values():
            for stream in streams:
                if stream["id"] == stream_id:
                    if "offers" in payload:
                        new_offers = []
                        for o in payload["offers"]:
                            so_id = self.next_stream_offer_id
                            self.next_stream_offer_id += 1
                            new_offers.append(
                                {
                                    "id": so_id,
                                    "stream_id": stream_id,
                                    "offer_id": int(o["offer_id"]),
                                    "share": int(o["share"]),
                                    "state": o.get("state", "active"),
                                }
                            )
                        stream["offers"] = new_offers
                    return stream
        raise KeitaroApiError(f"Stream {stream_id} not found", status_code=404)


@pytest.fixture()
def fake_kt() -> InMemoryFakeKeitaroClient:
    invalidate_catalog_cache()
    return InMemoryFakeKeitaroClient()


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session, fake_kt: InMemoryFakeKeitaroClient) -> Generator[TestClient, None, None]:
    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    def _override_kt() -> InMemoryFakeKeitaroClient:
        return fake_kt

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_kt_client] = _override_kt
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    invalidate_catalog_cache()
