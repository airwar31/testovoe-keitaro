from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Campaign(Base):
    """Locally persisted mirror of a Keitaro campaign."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    keitaro_id: Mapped[int] = mapped_column(Integer, unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    alias: Mapped[str | None] = mapped_column(String(128), nullable=True)

    domain_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    domain_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    group_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    traffic_source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    traffic_source_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    campaign_type: Mapped[str] = mapped_column(String(32), default="position", nullable=False)
    state: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    cost_type: Mapped[str] = mapped_column(String(16), default="CPC", nullable=False)
    cost_value: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cost_currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    cost_auto: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    streams: Mapped[list["Stream"]] = relationship(
        back_populates="campaign",
        cascade="all, delete-orphan",
        order_by="Stream.position",
    )


class Stream(Base):
    """Locally persisted mirror of a Keitaro stream inside a campaign."""

    __tablename__ = "streams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("campaigns.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    keitaro_id: Mapped[int] = mapped_column(Integer, unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    stream_type: Mapped[str] = mapped_column(String(32), default="regular", nullable=False)
    schema: Mapped[str] = mapped_column(String(32), default="landings", nullable=False)
    action_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    filters_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    state: Mapped[str] = mapped_column(String(32), default="active", nullable=False)

    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    campaign: Mapped["Campaign"] = relationship(back_populates="streams")
    offers: Mapped[list["StreamOffer"]] = relationship(
        back_populates="stream",
        cascade="all, delete-orphan",
        order_by="StreamOffer.position, StreamOffer.offer_id",
    )


class StreamOffer(Base):
    """Tracks both local draft and last-synced Keitaro state for an offer in a stream."""

    __tablename__ = "stream_offers"
    __table_args__ = (UniqueConstraint("stream_id", "offer_id", name="uq_stream_offer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stream_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("streams.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    offer_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    offer_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    offer_country_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    offer_payout: Mapped[float | None] = mapped_column(Float, nullable=True)
    offer_payout_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)

    # Local editor state (draft)
    local_share: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    local_state: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Last confirmed Keitaro state; None means offer was added only locally and not yet pushed
    synced_share: Mapped[int | None] = mapped_column(Integer, nullable=True)
    synced_state: Mapped[str | None] = mapped_column(String(16), nullable=True)

    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    stream: Mapped["Stream"] = relationship(back_populates="offers")
