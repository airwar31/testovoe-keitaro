from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings, get_settings
from app.keitaro_client import KeitaroClient
from app.schemas import (
    CatalogBootstrapOut,
    CountryOut,
    DomainOut,
    GroupOut,
    OfferOut,
    TrafficSourceOut,
)

# Common ISO 3166-1 alpha-2 country names (covers all catalog countries plus major geos)
COUNTRY_NAMES: dict[str, str] = {
    "AE": "United Arab Emirates",
    "AR": "Argentina",
    "AT": "Austria",
    "AU": "Australia",
    "AZ": "Azerbaijan",
    "BE": "Belgium",
    "BG": "Bulgaria",
    "BR": "Brazil",
    "BY": "Belarus",
    "CA": "Canada",
    "CH": "Switzerland",
    "CL": "Chile",
    "CN": "China",
    "CO": "Colombia",
    "CZ": "Czechia",
    "DE": "Germany",
    "DK": "Denmark",
    "EC": "Ecuador",
    "EE": "Estonia",
    "EG": "Egypt",
    "ES": "Spain",
    "FI": "Finland",
    "FR": "France",
    "GB": "United Kingdom",
    "GE": "Georgia",
    "GM": "Gambia",
    "GR": "Greece",
    "HK": "Hong Kong",
    "HR": "Croatia",
    "HU": "Hungary",
    "ID": "Indonesia",
    "IE": "Ireland",
    "IL": "Israel",
    "IN": "India",
    "IT": "Italy",
    "JP": "Japan",
    "KR": "South Korea",
    "KZ": "Kazakhstan",
    "LT": "Lithuania",
    "LV": "Latvia",
    "MA": "Morocco",
    "MD": "Moldova",
    "MX": "Mexico",
    "MY": "Malaysia",
    "NL": "Netherlands",
    "NO": "Norway",
    "NZ": "New Zealand",
    "PE": "Peru",
    "PH": "Philippines",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "RS": "Serbia",
    "RU": "Russia",
    "SA": "Saudi Arabia",
    "SE": "Sweden",
    "SG": "Singapore",
    "SK": "Slovakia",
    "TH": "Thailand",
    "TR": "Turkey",
    "TW": "Taiwan",
    "UA": "Ukraine",
    "US": "United States",
    "UZ": "Uzbekistan",
    "VN": "Vietnam",
    "ZA": "South Africa",
}


@dataclass
class _CatalogCache:
    fetched_at: float = 0.0
    domains: list[dict[str, Any]] = field(default_factory=list)
    groups: list[dict[str, Any]] = field(default_factory=list)
    traffic_sources: list[dict[str, Any]] = field(default_factory=list)
    offers: list[dict[str, Any]] = field(default_factory=list)


_CACHE = _CatalogCache()


def invalidate_catalog_cache() -> None:
    _CACHE.fetched_at = 0.0
    _CACHE.domains = []
    _CACHE.groups = []
    _CACHE.traffic_sources = []
    _CACHE.offers = []


class CatalogService:
    """Fetches and caches read-only Keitaro catalogs (domains, groups, sources, offers)."""

    def __init__(self, kt: KeitaroClient, settings: Settings | None = None) -> None:
        self.kt = kt
        self.settings = settings or get_settings()

    def _is_fresh(self) -> bool:
        if not _CACHE.fetched_at or not _CACHE.offers:
            return False
        return (time.monotonic() - _CACHE.fetched_at) < self.settings.catalog_cache_ttl_seconds

    def ensure_loaded(self, refresh: bool = False) -> _CatalogCache:
        if refresh or not self._is_fresh():
            _CACHE.domains = self.kt.get_domains()
            _CACHE.groups = self.kt.get_groups("campaigns")
            _CACHE.traffic_sources = self.kt.get_traffic_sources()
            _CACHE.offers = self.kt.get_offers()
            _CACHE.fetched_at = time.monotonic()
        return _CACHE

    def get_domains(self, refresh: bool = False) -> list[DomainOut]:
        cache = self.ensure_loaded(refresh=refresh)
        return [DomainOut(id=d["id"], name=d["name"], state=d.get("state")) for d in cache.domains]

    def get_groups(self, refresh: bool = False) -> list[GroupOut]:
        cache = self.ensure_loaded(refresh=refresh)
        return [GroupOut(id=g["id"], name=g["name"], type=g.get("type")) for g in cache.groups]

    def get_traffic_sources(self, refresh: bool = False) -> list[TrafficSourceOut]:
        cache = self.ensure_loaded(refresh=refresh)
        return [TrafficSourceOut(id=t["id"], name=t["name"], state=t.get("state")) for t in cache.traffic_sources]

    def get_offers(self, query: str | None = None, geo: str | None = None, refresh: bool = False) -> list[OfferOut]:
        cache = self.ensure_loaded(refresh=refresh)
        offers = [self._to_offer_out(o) for o in cache.offers]
        if geo:
            g = geo.strip().upper()
            offers = [o for o in offers if g in [c.upper() for c in o.country]]
        if query:
            q = query.strip().lower()
            offers = [
                o for o in offers
                if q in str(o.id).lower()
                or q in o.name.lower()
                or any(q in c.lower() for c in o.country)
            ]
        return offers

    def get_offer_map(self, refresh: bool = False) -> dict[int, OfferOut]:
        return {o.id: o for o in self.get_offers(refresh=refresh)}

    def get_offer_by_id(self, offer_id: int) -> OfferOut:
        offer_map = self.get_offer_map()
        if offer_id in offer_map:
            return offer_map[offer_id]
        raw = self.kt.get_offer(offer_id)
        return self._to_offer_out(raw)

    def get_countries(self, refresh: bool = False) -> list[CountryOut]:
        offers = self.get_offers(refresh=refresh)
        counts: dict[str, int] = {}
        for o in offers:
            for c in o.country:
                code = c.upper()
                counts[code] = counts.get(code, 0) + 1

        all_codes = sorted(set(COUNTRY_NAMES.keys()) | set(counts.keys()))
        # Put countries that have offers first (by offer count desc, then code), then remaining ISO codes
        all_codes.sort(key=lambda code: (0 if counts.get(code, 0) > 0 else 1, -counts.get(code, 0), code))
        return [
            CountryOut(
                code=code,
                name=COUNTRY_NAMES.get(code, code),
                offers_count=counts.get(code, 0),
            )
            for code in all_codes
        ]

    def get_bootstrap(self, refresh: bool = False) -> CatalogBootstrapOut:
        self.ensure_loaded(refresh=refresh)
        return CatalogBootstrapOut(
            domains=self.get_domains(),
            groups=self.get_groups(),
            traffic_sources=self.get_traffic_sources(),
            offers=self.get_offers(),
            countries=self.get_countries(),
            default_campaign_prefix=self.settings.default_campaign_prefix,
        )

    @staticmethod
    def _to_offer_out(raw: dict[str, Any]) -> OfferOut:
        countries = raw.get("country") or []
        if isinstance(countries, str):
            countries = [c.strip() for c in countries.split(",") if c.strip()]
        return OfferOut(
            id=int(raw["id"]),
            name=raw.get("name") or f"Offer #{raw['id']}",
            country=countries,
            payout_value=float(raw.get("payout_value") or 0.0),
            payout_currency=raw.get("payout_currency") or "USD",
            payout_type=raw.get("payout_type") or "CPA",
            state=raw.get("state") or "active",
            group_id=raw.get("group_id"),
            affiliate_network_id=raw.get("affiliate_network_id"),
            offer_type=raw.get("offer_type"),
            action_type=raw.get("action_type"),
            notes=raw.get("notes") or "",
        )
