from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


# --- Catalog schemas ---


class DomainOut(BaseModel):
    id: int
    name: str
    state: str | None = None


class GroupOut(BaseModel):
    id: int
    name: str
    type: str | None = None


class TrafficSourceOut(BaseModel):
    id: int
    name: str
    state: str | None = None


class OfferOut(BaseModel):
    id: int
    name: str
    country: list[str] = Field(default_factory=list)
    payout_value: float = 0.0
    payout_currency: str = "USD"
    payout_type: str = "CPA"
    state: str = "active"
    group_id: int | None = None
    affiliate_network_id: int | None = None
    offer_type: str | None = None
    action_type: str | None = None
    notes: str = ""


class CountryOut(BaseModel):
    code: str
    name: str
    offers_count: int = 0


class CatalogBootstrapOut(BaseModel):
    domains: list[DomainOut]
    groups: list[GroupOut]
    traffic_sources: list[TrafficSourceOut]
    offers: list[OfferOut]
    countries: list[CountryOut]
    default_campaign_prefix: str


# --- Campaign Creator schemas ---


class CampaignCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    geo: str = Field(..., min_length=2, description="ISO-2 country code or comma-separated list (e.g. AU or MX,AU,RO)")
    offer_id: int = Field(..., ge=1)
    domain_id: int | None = None
    group_id: int | None = None
    traffic_source_id: int | None = None
    campaign_type: Literal["position", "weight"] = "position"
    cost_type: Literal["CPC", "CPUC", "CPM"] = "CPC"
    cost_value: float = Field(default=0.0, ge=0.0)
    cost_currency: Literal["USD", "EUR", "RUB", "UAH", "GBP"] = "USD"
    cost_auto: bool = True

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Campaign name cannot be empty.")
        return cleaned

    def parsed_geos(self) -> list[str]:
        parts = [p.strip().upper() for p in self.geo.replace(";", ",").split(",") if p.strip()]
        seen: set[str] = set()
        result: list[str] = []
        for code in parts:
            if len(code) != 2 or not code.isalpha():
                raise ValueError(f"Invalid country geo-code '{code}'. Expected 2-letter ISO code (e.g. AU, US, RO).")
            if code not in seen:
                seen.add(code)
                result.append(code)
        if not result:
            raise ValueError("At least one country geo-code is required.")
        return result


# --- Stream & Editor schemas ---


class StreamFilterOut(BaseModel):
    id: int | None = None
    name: str
    mode: str
    payload: list[str] | str = Field(default_factory=list)


class StreamOfferOut(BaseModel):
    id: int
    offer_id: int
    offer_name: str | None = None
    offer_country: list[str] = Field(default_factory=list)
    offer_payout: float | None = None
    offer_payout_currency: str | None = None
    local_share: int
    local_state: Literal["active", "removed"]
    is_pinned: bool
    synced_share: int | None = None
    synced_state: Literal["active", "removed"] | None = None
    is_modified: bool = False


class StreamOut(BaseModel):
    id: int
    keitaro_id: int
    name: str
    position: int
    stream_type: str
    schema_type: str = Field(..., alias="schema")
    action_type: str | None = None
    action_payload: str | None = None
    filters: list[StreamFilterOut] = Field(default_factory=list)
    state: str
    is_offers_stream: bool
    is_dirty: bool
    active_offers_count: int
    removed_offers_count: int
    active_share_sum: int
    offers: list[StreamOfferOut] = Field(default_factory=list)
    kt_stream_url: str

    model_config = {"populate_by_name": True}


class CampaignSummaryOut(BaseModel):
    id: int
    keitaro_id: int
    name: str
    alias: str | None = None
    domain_id: int | None = None
    domain_name: str | None = None
    group_id: int | None = None
    group_name: str | None = None
    traffic_source_id: int | None = None
    traffic_source_name: str | None = None
    campaign_type: str
    state: str
    streams_count: int = 0
    active_offers_count: int = 0
    geo_targets: list[str] = Field(default_factory=list)
    has_unsynced_changes: bool = False
    view_in_kt_url: str
    last_synced_at: datetime | None = None
    created_at: datetime


class CampaignDetailOut(CampaignSummaryOut):
    cost_type: str
    cost_value: float
    cost_currency: str
    cost_auto: bool
    streams: list[StreamOut] = Field(default_factory=list)


# --- Stream mutation payloads ---


class StreamAddOfferIn(BaseModel):
    offer_id: int = Field(..., ge=1)


class StreamSetShareIn(BaseModel):
    share: int = Field(..., ge=0, le=100)
    pin: bool = True
