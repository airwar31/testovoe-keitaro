"""Initial schema: campaigns, streams, stream_offers

Revision ID: 20261127_0001
Revises:
Create Date: 2026-11-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261127_0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "campaigns",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("keitaro_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("alias", sa.String(length=128), nullable=True),
        sa.Column("domain_id", sa.Integer(), nullable=True),
        sa.Column("domain_name", sa.String(length=255), nullable=True),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("group_name", sa.String(length=255), nullable=True),
        sa.Column("traffic_source_id", sa.Integer(), nullable=True),
        sa.Column("traffic_source_name", sa.String(length=255), nullable=True),
        sa.Column("campaign_type", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("cost_type", sa.String(length=16), nullable=False),
        sa.Column("cost_value", sa.Float(), nullable=False),
        sa.Column("cost_currency", sa.String(length=8), nullable=False),
        sa.Column("cost_auto", sa.Boolean(), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_campaigns_keitaro_id"), "campaigns", ["keitaro_id"], unique=True)

    op.create_table(
        "streams",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("keitaro_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("stream_type", sa.String(length=32), nullable=False),
        sa.Column("schema", sa.String(length=32), nullable=False),
        sa.Column("action_type", sa.String(length=32), nullable=True),
        sa.Column("action_payload", sa.Text(), nullable=True),
        sa.Column("filters_json", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["campaigns.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_streams_campaign_id"), "streams", ["campaign_id"], unique=False)
    op.create_index(op.f("ix_streams_keitaro_id"), "streams", ["keitaro_id"], unique=True)

    op.create_table(
        "stream_offers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("stream_id", sa.Integer(), nullable=False),
        sa.Column("offer_id", sa.Integer(), nullable=False),
        sa.Column("offer_name", sa.String(length=512), nullable=True),
        sa.Column("offer_country_json", sa.Text(), nullable=False),
        sa.Column("offer_payout", sa.Float(), nullable=True),
        sa.Column("offer_payout_currency", sa.String(length=8), nullable=True),
        sa.Column("local_share", sa.Integer(), nullable=False),
        sa.Column("local_state", sa.String(length=16), nullable=False),
        sa.Column("is_pinned", sa.Boolean(), nullable=False),
        sa.Column("synced_share", sa.Integer(), nullable=True),
        sa.Column("synced_state", sa.String(length=16), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["stream_id"], ["streams.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stream_id", "offer_id", name="uq_stream_offer"),
    )
    op.create_index(op.f("ix_stream_offers_offer_id"), "stream_offers", ["offer_id"], unique=False)
    op.create_index(op.f("ix_stream_offers_stream_id"), "stream_offers", ["stream_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_stream_offers_stream_id"), table_name="stream_offers")
    op.drop_index(op.f("ix_stream_offers_offer_id"), table_name="stream_offers")
    op.drop_table("stream_offers")
    op.drop_index(op.f("ix_streams_keitaro_id"), table_name="streams")
    op.drop_index(op.f("ix_streams_campaign_id"), table_name="streams")
    op.drop_table("streams")
    op.drop_index(op.f("ix_campaigns_keitaro_id"), table_name="campaigns")
    op.drop_table("campaigns")
