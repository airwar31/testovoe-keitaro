from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import Settings, get_settings
from app.keitaro_client import KeitaroApiError, KeitaroClient
from app.models import Campaign, Stream, StreamOffer, utcnow
from app.schemas import (
    CampaignCreateIn,
    CampaignDetailOut,
    CampaignSummaryOut,
    OfferOut,
    StreamFilterOut,
    StreamOfferOut,
    StreamOut,
)
from app.services import share_math
from app.services.catalog_service import CatalogService


class DomainNotFoundError(ValueError):
    """Raised when a campaign, stream, or offer is missing locally."""


class CampaignService:
    """Orchestrates Keitaro campaign creation, stream synchronization, and split offer editing."""

    def __init__(
        self,
        db: Session,
        kt: KeitaroClient,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.kt = kt
        self.settings = settings or get_settings()
        self.catalog = CatalogService(kt=kt, settings=self.settings)

    # --- Campaign Creator ---

    def create_campaign(self, payload: CampaignCreateIn) -> CampaignDetailOut:
        geos = payload.parsed_geos()

        # Verify selected offer exists in Keitaro before creating campaign
        offer = self.catalog.get_offer_by_id(payload.offer_id)

        # Resolve domain / group / traffic_source defaults from Keitaro catalogs
        domains = self.catalog.get_domains()
        groups = self.catalog.get_groups()
        sources = self.catalog.get_traffic_sources()

        domain = self._resolve_entity(domains, payload.domain_id, "domain")
        group = self._resolve_entity(groups, payload.group_id, "group")
        source = self._resolve_entity(sources, payload.traffic_source_id, "traffic source")

        kt_campaign_payload: dict[str, Any] = {
            "name": payload.name,
            "type": payload.campaign_type,
            "state": "active",
            "cost_type": payload.cost_type,
            "cost_value": payload.cost_value,
            "cost_currency": payload.cost_currency,
            "cost_auto": payload.cost_auto,
        }
        if domain is not None:
            kt_campaign_payload["domain_id"] = domain.id
        if group is not None:
            kt_campaign_payload["group_id"] = group.id
        if source is not None:
            kt_campaign_payload["traffic_source_id"] = source.id

        kt_campaign = self.kt.create_campaign(kt_campaign_payload)
        kt_campaign_id = int(kt_campaign["id"])

        try:
            geo_label = ",".join(geos)
            kt_stream_1 = self.kt.create_stream(
                {
                    "campaign_id": kt_campaign_id,
                    "name": f"Geo {geo_label} -> Google",
                    "type": "regular",
                    "position": 1,
                    "schema": "redirect",
                    "action_type": "http",
                    "action_payload": "https://google.com",
                    "state": "active",
                    "filters": [{"name": "country", "mode": "accept", "payload": geos}],
                }
            )
            kt_stream_2 = self.kt.create_stream(
                {
                    "campaign_id": kt_campaign_id,
                    "name": "Offers",
                    "type": "default",
                    "position": 2,
                    "schema": "landings",
                    "state": "active",
                    "offers": [{"offer_id": offer.id, "share": 100, "state": "active"}],
                }
            )
        except Exception:
            # Roll back partial campaign in Keitaro so failed creates don't leave broken campaigns
            try:
                self.kt.delete_campaign(kt_campaign_id)
            except Exception:
                pass
            raise

        offer_map = {offer.id: offer}
        campaign = self._upsert_campaign_from_kt(
            kt_campaign,
            domain_name=domain.name if domain else kt_campaign.get("domain"),
            group_name=group.name if group else kt_campaign.get("group"),
            source_name=source.name if source else None,
        )
        self._sync_streams_rows(campaign, [kt_stream_1, kt_stream_2], offer_map=offer_map, drop_missing_streams=True)
        self.db.commit()
        return self.get_campaign_detail(kt_campaign_id, auto_fetch=False)

    # --- Campaign Listing & Fetch ---

    def list_campaigns(self, sync_from_kt: bool = False) -> list[CampaignSummaryOut]:
        local_campaigns = list(
            self.db.scalars(
                select(Campaign)
                .options(selectinload(Campaign.streams).selectinload(Stream.offers))
                .order_by(Campaign.keitaro_id.desc())
            ).all()
        )

        if sync_from_kt or not local_campaigns:
            kt_campaigns = self.kt.list_campaigns(limit=100, offset=0)
            domains_by_id = {d.id: d.name for d in self.catalog.get_domains()}
            groups_by_id = {g.id: g.name for g in self.catalog.get_groups()}
            sources_by_id = {s.id: s.name for s in self.catalog.get_traffic_sources()}

            kt_ids: set[int] = set()
            for raw in kt_campaigns:
                cid = int(raw["id"])
                kt_ids.add(cid)
                self._upsert_campaign_from_kt(
                    raw,
                    domain_name=domains_by_id.get(raw.get("domain_id")) or raw.get("domain"),
                    group_name=groups_by_id.get(raw.get("group_id")) or raw.get("group"),
                    source_name=sources_by_id.get(raw.get("traffic_source_id")),
                )

            # Remove stale local campaigns that were deleted on Keitaro when we retrieved the full top page
            if sync_from_kt and len(kt_campaigns) < 100:
                for camp in local_campaigns:
                    if camp.keitaro_id not in kt_ids:
                        self.db.delete(camp)

            self.db.commit()
            local_campaigns = list(
                self.db.scalars(
                    select(Campaign)
                    .options(selectinload(Campaign.streams).selectinload(Stream.offers))
                    .order_by(Campaign.keitaro_id.desc())
                ).all()
            )

        return [self._build_campaign_summary(c) for c in local_campaigns]

    def get_campaign_detail(self, keitaro_campaign_id: int, auto_fetch: bool = True) -> CampaignDetailOut:
        campaign = self._load_campaign_orm(keitaro_campaign_id)
        if campaign is None or (auto_fetch and not campaign.streams):
            return self.fetch_streams_from_kt(keitaro_campaign_id)
        return self._build_campaign_detail(campaign)

    def fetch_streams_from_kt(self, keitaro_campaign_id: int) -> CampaignDetailOut:
        try:
            kt_campaign = self.kt.get_campaign(keitaro_campaign_id)
            kt_streams = self.kt.get_campaign_streams(keitaro_campaign_id)
        except KeitaroApiError as exc:
            if exc.status_code == 404:
                local = self._load_campaign_orm(keitaro_campaign_id)
                if local is not None:
                    self.db.delete(local)
                    self.db.commit()
            raise

        offer_map = self.catalog.get_offer_map()
        domains_by_id = {d.id: d.name for d in self.catalog.get_domains()}
        groups_by_id = {g.id: g.name for g in self.catalog.get_groups()}
        sources_by_id = {s.id: s.name for s in self.catalog.get_traffic_sources()}

        campaign = self._upsert_campaign_from_kt(
            kt_campaign,
            domain_name=domains_by_id.get(kt_campaign.get("domain_id")) or kt_campaign.get("domain"),
            group_name=groups_by_id.get(kt_campaign.get("group_id")) or kt_campaign.get("group"),
            source_name=sources_by_id.get(kt_campaign.get("traffic_source_id")),
        )
        self._sync_streams_rows(campaign, kt_streams, offer_map=offer_map, drop_missing_streams=True)
        self.db.commit()

        fresh = self._load_campaign_orm(keitaro_campaign_id)
        assert fresh is not None
        return self._build_campaign_detail(fresh)

    def delete_campaign(self, keitaro_campaign_id: int) -> None:
        try:
            self.kt.delete_campaign(keitaro_campaign_id)
        except KeitaroApiError as exc:
            if exc.status_code != 404:
                raise
        local = self._load_campaign_orm(keitaro_campaign_id)
        if local is not None:
            self.db.delete(local)
            self.db.commit()

    # --- Stream Offer Mutations (Local Draft + Sync) ---

    def add_offer_to_stream(self, keitaro_campaign_id: int, stream_kt_id: int, offer_id: int) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        offer_meta = self.catalog.get_offer_by_id(offer_id)

        items = self._to_share_items(stream.offers)
        share_math.add_offer(items, offer_id)
        self._apply_share_items_to_orm(stream, items, offer_meta_map={offer_id: offer_meta})
        self.db.commit()

        refreshed = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        return self._build_stream_out(refreshed)

    def remove_offer_from_stream(self, keitaro_campaign_id: int, stream_kt_id: int, offer_id: int) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        items = self._to_share_items(stream.offers)
        share_math.remove_offer(items, offer_id)
        self._apply_share_items_to_orm(stream, items)
        self.db.commit()
        return self._build_stream_out(self._load_editable_stream(keitaro_campaign_id, stream_kt_id))

    def restore_offer_in_stream(self, keitaro_campaign_id: int, stream_kt_id: int, offer_id: int) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        items = self._to_share_items(stream.offers)
        share_math.bring_back_offer(items, offer_id)
        self._apply_share_items_to_orm(stream, items)
        self.db.commit()
        return self._build_stream_out(self._load_editable_stream(keitaro_campaign_id, stream_kt_id))

    def toggle_offer_pin(self, keitaro_campaign_id: int, stream_kt_id: int, offer_id: int) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        items = self._to_share_items(stream.offers)
        share_math.toggle_pin(items, offer_id)
        self._apply_share_items_to_orm(stream, items)
        self.db.commit()
        return self._build_stream_out(self._load_editable_stream(keitaro_campaign_id, stream_kt_id))

    def set_offer_share(
        self, keitaro_campaign_id: int, stream_kt_id: int, offer_id: int, share: int, pin: bool = True
    ) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        items = self._to_share_items(stream.offers)
        share_math.set_offer_share(items, offer_id, share, pin=pin)
        self._apply_share_items_to_orm(stream, items)
        self.db.commit()
        return self._build_stream_out(self._load_editable_stream(keitaro_campaign_id, stream_kt_id))

    def equalize_stream_shares(self, keitaro_campaign_id: int, stream_kt_id: int) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        items = self._to_share_items(stream.offers)
        share_math.equalize_offers(items, include_pinned=True)
        self._apply_share_items_to_orm(stream, items)
        self.db.commit()
        return self._build_stream_out(self._load_editable_stream(keitaro_campaign_id, stream_kt_id))

    def cancel_stream_changes(self, keitaro_campaign_id: int, stream_kt_id: int) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        for row in list(stream.offers):
            if row.synced_state is None:
                # Added locally and never pushed -> discard completely
                stream.offers.remove(row)
                self.db.delete(row)
                continue
            row.local_state = row.synced_state
            row.local_share = row.synced_share if row.synced_share is not None else 0
            if row.local_state == "removed":
                row.is_pinned = False
        self.db.flush()
        self.db.commit()
        return self._build_stream_out(self._load_editable_stream(keitaro_campaign_id, stream_kt_id))

    def push_stream_to_kt(self, keitaro_campaign_id: int, stream_kt_id: int) -> StreamOut:
        stream = self._load_editable_stream(keitaro_campaign_id, stream_kt_id)
        active_rows = sorted(
            (r for r in stream.offers if r.local_state == "active"),
            key=lambda r: (r.position, r.offer_id),
        )

        kt_offers_payload = [
            {
                "offer_id": r.offer_id,
                "share": r.local_share,
                "state": "active",
            }
            for r in active_rows
        ]
        updated_kt_stream = self.kt.update_stream(stream.keitaro_id, {"offers": kt_offers_payload})
        offer_map = self.catalog.get_offer_map()

        self._sync_single_stream_offers(
            stream,
            updated_kt_stream.get("offers") or [],
            offer_map=offer_map,
            preserve_pins=True,
        )
        stream.last_synced_at = utcnow()
        stream.campaign.last_synced_at = utcnow()
        self.db.commit()
        return self._build_stream_out(self._load_editable_stream(keitaro_campaign_id, stream_kt_id))

    # --- Internal Helpers ---

    @staticmethod
    def _resolve_entity(entities: list[Any], requested_id: int | None, label: str) -> Any:
        if not entities:
            if requested_id is not None:
                raise DomainNotFoundError(f"Selected {label} (id={requested_id}) not found in Keitaro.")
            return None
        if requested_id is None:
            return entities[0]
        match = next((e for e in entities if e.id == requested_id), None)
        if match is None:
            raise DomainNotFoundError(f"Selected {label} (id={requested_id}) not found in Keitaro.")
        return match

    def _load_campaign_orm(self, keitaro_campaign_id: int) -> Campaign | None:
        return self.db.scalar(
            select(Campaign)
            .where(Campaign.keitaro_id == keitaro_campaign_id)
            .options(selectinload(Campaign.streams).selectinload(Stream.offers))
            .execution_options(populate_existing=True)
        )

    def _load_editable_stream(self, keitaro_campaign_id: int, stream_kt_id: int) -> Stream:
        campaign = self._load_campaign_orm(keitaro_campaign_id)
        if campaign is None:
            raise DomainNotFoundError(f"Campaign {keitaro_campaign_id} not found.")
        stream = next((s for s in campaign.streams if s.keitaro_id == stream_kt_id), None)
        if stream is None:
            raise DomainNotFoundError(f"Stream {stream_kt_id} not found in campaign {keitaro_campaign_id}.")
        if not self._is_offers_stream(stream):
            raise share_math.ShareValidationError(
                f"Stream '{stream.name}' uses schema '{stream.schema}', which does not manage offers."
            )
        return stream

    def _upsert_campaign_from_kt(
        self,
        raw: dict[str, Any],
        domain_name: str | None = None,
        group_name: str | None = None,
        source_name: str | None = None,
    ) -> Campaign:
        cid = int(raw["id"])
        campaign = self.db.scalar(select(Campaign).where(Campaign.keitaro_id == cid))
        now = utcnow()
        if campaign is None:
            campaign = Campaign(keitaro_id=cid, name=raw.get("name") or f"Campaign {cid}")
            self.db.add(campaign)

        campaign.name = raw.get("name") or campaign.name
        campaign.alias = raw.get("alias")
        campaign.domain_id = raw.get("domain_id")
        campaign.domain_name = domain_name or raw.get("domain") or campaign.domain_name
        campaign.group_id = raw.get("group_id")
        campaign.group_name = group_name or raw.get("group") or campaign.group_name
        campaign.traffic_source_id = raw.get("traffic_source_id")
        if source_name is not None:
            campaign.traffic_source_name = source_name
        campaign.campaign_type = raw.get("type") or "position"
        campaign.state = raw.get("state") or "active"
        campaign.cost_type = raw.get("cost_type") or "CPC"
        campaign.cost_value = float(raw.get("cost_value") or 0.0)
        campaign.cost_currency = raw.get("cost_currency") or "USD"
        campaign.cost_auto = bool(raw.get("cost_auto", True))
        campaign.last_synced_at = now
        self.db.flush()
        return campaign

    def _sync_streams_rows(
        self,
        campaign: Campaign,
        kt_streams: list[dict[str, Any]],
        offer_map: dict[int, OfferOut],
        drop_missing_streams: bool = True,
    ) -> None:
        now = utcnow()
        existing_streams = {
            s.keitaro_id: s
            for s in self.db.scalars(
                select(Stream).where(Stream.campaign_id == campaign.id).options(selectinload(Stream.offers))
            ).all()
        }
        seen_stream_ids: set[int] = set()

        for raw in kt_streams:
            sid = int(raw["id"])
            seen_stream_ids.add(sid)
            stream = existing_streams.get(sid)
            if stream is None:
                stream = Stream(
                    campaign_id=campaign.id,
                    keitaro_id=sid,
                    name=raw.get("name") or f"Stream {sid}",
                )
                self.db.add(stream)

            stream.name = raw.get("name") or f"Stream {sid}"
            stream.position = int(raw.get("position") or 1)
            stream.stream_type = raw.get("type") or "regular"
            stream.schema = raw.get("schema") or "landings"
            stream.action_type = raw.get("action_type")
            stream.action_payload = raw.get("action_payload")
            stream.filters_json = json.dumps(raw.get("filters") or [], ensure_ascii=False)
            stream.state = raw.get("state") or "active"
            stream.last_synced_at = now
            self.db.flush()

            self._sync_single_stream_offers(
                stream,
                raw.get("offers") or [],
                offer_map=offer_map,
                preserve_pins=False,
            )

        if drop_missing_streams:
            for sid, stream in existing_streams.items():
                if sid not in seen_stream_ids:
                    if stream in campaign.streams:
                        campaign.streams.remove(stream)
                    self.db.delete(stream)
        self.db.flush()

    def _sync_single_stream_offers(
        self,
        stream: Stream,
        kt_offers: list[dict[str, Any]],
        offer_map: dict[int, OfferOut],
        preserve_pins: bool,
    ) -> None:
        existing_by_offer = {row.offer_id: row for row in stream.offers}
        seen_offer_ids: set[int] = set()
        next_pos = max((r.position for r in stream.offers), default=-1) + 1

        for idx, raw_offer in enumerate(kt_offers):
            oid = int(raw_offer["offer_id"])
            seen_offer_ids.add(oid)
            share = int(raw_offer.get("share") or 0)
            kt_state = raw_offer.get("state") or "active"
            local_state = "active" if kt_state == "active" else "removed"
            meta = offer_map.get(oid)

            row = existing_by_offer.get(oid)
            if row is None:
                row = StreamOffer(
                    stream_id=stream.id,
                    offer_id=oid,
                    position=next_pos + idx,
                )
                self.db.add(row)
                stream.offers.append(row)
                is_pinned = False
            else:
                is_pinned = row.is_pinned if (preserve_pins and local_state == "active") else False

            if meta is not None:
                row.offer_name = meta.name
                row.offer_country_json = json.dumps(meta.country)
                row.offer_payout = meta.payout_value
                row.offer_payout_currency = meta.payout_currency
            elif not row.offer_name:
                row.offer_name = f"Offer #{oid}"

            row.local_share = share if local_state == "active" else 0
            row.local_state = local_state
            row.is_pinned = is_pinned
            row.synced_share = share if local_state == "active" else 0
            row.synced_state = local_state

        # Any offer previously known in local DB but absent from KT stays as 'removed' history (BRING BACK!)
        for oid, row in list(existing_by_offer.items()):
            if oid in seen_offer_ids:
                continue
            if row.synced_state is None:
                # Never existed in KT -> remove draft entry on FETCH
                stream.offers.remove(row)
                self.db.delete(row)
                continue
            row.local_state = "removed"
            row.local_share = 0
            row.is_pinned = False
            row.synced_state = "removed"
            row.synced_share = 0

        self.db.flush()

    @staticmethod
    def _to_share_items(rows: list[StreamOffer]) -> list[share_math.ShareItem]:
        return [
            share_math.ShareItem(
                offer_id=r.offer_id,
                share=r.local_share,
                state="active" if r.local_state == "active" else "removed",
                is_pinned=r.is_pinned,
                synced_share=r.synced_share,
                synced_state=(
                    "active"
                    if r.synced_state == "active"
                    else ("removed" if r.synced_state == "removed" else None)
                ),
                position=r.position,
            )
            for r in rows
        ]

    def _apply_share_items_to_orm(
        self,
        stream: Stream,
        items: list[share_math.ShareItem],
        offer_meta_map: dict[int, OfferOut] | None = None,
    ) -> None:
        existing = {r.offer_id: r for r in stream.offers}
        offer_meta_map = offer_meta_map or {}

        for item in items:
            row = existing.get(item.offer_id)
            if row is None:
                meta = offer_meta_map.get(item.offer_id)
                row = StreamOffer(
                    stream_id=stream.id,
                    offer_id=item.offer_id,
                    offer_name=meta.name if meta else f"Offer #{item.offer_id}",
                    offer_country_json=json.dumps(meta.country) if meta else "[]",
                    offer_payout=meta.payout_value if meta else None,
                    offer_payout_currency=meta.payout_currency if meta else None,
                    position=item.position,
                    synced_share=item.synced_share,
                    synced_state=item.synced_state,
                )
                self.db.add(row)
                stream.offers.append(row)
            row.local_share = item.share
            row.local_state = item.state
            row.is_pinned = item.is_pinned
            row.position = item.position

        self.db.flush()

    @staticmethod
    def _is_offers_stream(stream: Stream) -> bool:
        return stream.schema in ("landings", "offers") or stream.stream_type == "default"

    def _build_stream_out(self, stream: Stream) -> StreamOut:
        items = self._to_share_items(stream.offers)
        is_dirty = share_math.compute_is_dirty(items)
        row_by_oid = {r.offer_id: r for r in stream.offers}

        sorted_items = sorted(items, key=share_math.sort_key)
        offer_outs: list[StreamOfferOut] = []
        for item in sorted_items:
            row = row_by_oid[item.offer_id]
            try:
                countries = json.loads(row.offer_country_json or "[]")
            except ValueError:
                countries = []
            is_modified = (
                row.synced_state is None
                or row.local_state != row.synced_state
                or (row.local_state == "active" and row.local_share != row.synced_share)
            )
            offer_outs.append(
                StreamOfferOut(
                    id=row.id,
                    offer_id=row.offer_id,
                    offer_name=row.offer_name,
                    offer_country=countries,
                    offer_payout=row.offer_payout,
                    offer_payout_currency=row.offer_payout_currency,
                    local_share=row.local_share,
                    local_state="active" if row.local_state == "active" else "removed",
                    is_pinned=row.is_pinned,
                    synced_share=row.synced_share,
                    synced_state=(
                        "active"
                        if row.synced_state == "active"
                        else ("removed" if row.synced_state == "removed" else None)
                    ),
                    is_modified=is_modified,
                )
            )

        try:
            raw_filters = json.loads(stream.filters_json or "[]")
        except ValueError:
            raw_filters = []

        filters = [
            StreamFilterOut(
                id=f.get("id"),
                name=f.get("name", ""),
                mode=f.get("mode", "accept"),
                payload=f.get("payload", []),
            )
            for f in raw_filters
            if isinstance(f, dict)
        ]

        active_offers = [o for o in offer_outs if o.local_state == "active"]
        removed_offers = [o for o in offer_outs if o.local_state == "removed"]

        return StreamOut(
            id=stream.id,
            keitaro_id=stream.keitaro_id,
            name=stream.name,
            position=stream.position,
            stream_type=stream.stream_type,
            schema=stream.schema,
            action_type=stream.action_type,
            action_payload=stream.action_payload,
            filters=filters,
            state=stream.state,
            is_offers_stream=self._is_offers_stream(stream),
            is_dirty=is_dirty,
            active_offers_count=len(active_offers),
            removed_offers_count=len(removed_offers),
            active_share_sum=sum(o.local_share for o in active_offers),
            offers=offer_outs,
            kt_stream_url=self.settings.campaign_admin_url(stream.campaign.keitaro_id),
        )

    def _build_campaign_summary(self, campaign: Campaign) -> CampaignSummaryOut:
        geo_targets: list[str] = []
        active_offers_count = 0
        has_dirty = False

        for s in campaign.streams:
            try:
                filters = json.loads(s.filters_json or "[]")
            except ValueError:
                filters = []
            for f in filters:
                if isinstance(f, dict) and f.get("name") == "country":
                    p = f.get("payload") or []
                    if isinstance(p, list):
                        for code in p:
                            c = str(code).upper()
                            if c not in geo_targets:
                                geo_targets.append(c)
                    elif isinstance(p, str):
                        for code in p.split(","):
                            c = code.strip().upper()
                            if c and c not in geo_targets:
                                geo_targets.append(c)

            items = self._to_share_items(s.offers)
            if share_math.compute_is_dirty(items):
                has_dirty = True
            active_offers_count += sum(1 for o in s.offers if o.local_state == "active")

        return CampaignSummaryOut(
            id=campaign.id,
            keitaro_id=campaign.keitaro_id,
            name=campaign.name,
            alias=campaign.alias,
            domain_id=campaign.domain_id,
            domain_name=campaign.domain_name,
            group_id=campaign.group_id,
            group_name=campaign.group_name,
            traffic_source_id=campaign.traffic_source_id,
            traffic_source_name=campaign.traffic_source_name,
            campaign_type=campaign.campaign_type,
            state=campaign.state,
            streams_count=len(campaign.streams),
            active_offers_count=active_offers_count,
            geo_targets=geo_targets,
            has_unsynced_changes=has_dirty,
            view_in_kt_url=self.settings.campaign_admin_url(campaign.keitaro_id),
            last_synced_at=campaign.last_synced_at,
            created_at=campaign.created_at,
        )

    def _build_campaign_detail(self, campaign: Campaign) -> CampaignDetailOut:
        summary = self._build_campaign_summary(campaign)
        # Show offer streams prominently first (just like Flow 2 on top in video) or sorted nicely;
        # Wait: keep Flow 2 (offers) first, or position order? In video Flow 2 (#2) is at the top and Flow 1 (#1) below!
        streams_sorted = sorted(
            campaign.streams,
            key=lambda s: (0 if self._is_offers_stream(s) else 1, s.position, s.keitaro_id),
        )
        return CampaignDetailOut(
            **summary.model_dump(),
            cost_type=campaign.cost_type,
            cost_value=campaign.cost_value,
            cost_currency=campaign.cost_currency,
            cost_auto=campaign.cost_auto,
            streams=[self._build_stream_out(s) for s in streams_sorted],
        )
