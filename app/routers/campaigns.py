from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_kt_client
from app.keitaro_client import KeitaroClient
from app.schemas import (
    CampaignCreateIn,
    CampaignDetailOut,
    CampaignSummaryOut,
    StreamAddOfferIn,
    StreamOut,
    StreamSetShareIn,
)
from app.services.campaign_service import CampaignService

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])


def _service(db: Session, kt: KeitaroClient) -> CampaignService:
    return CampaignService(db=db, kt=kt, settings=get_settings())


@router.get("", response_model=list[CampaignSummaryOut])
def list_campaigns(
    sync: bool = Query(default=False, description="Fetch latest campaigns list from Keitaro"),
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> list[CampaignSummaryOut]:
    return _service(db, kt).list_campaigns(sync_from_kt=sync)


@router.post("", response_model=CampaignDetailOut, status_code=status.HTTP_201_CREATED)
def create_campaign(
    payload: CampaignCreateIn,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> CampaignDetailOut:
    return _service(db, kt).create_campaign(payload)


@router.get("/{keitaro_campaign_id}", response_model=CampaignDetailOut)
def get_campaign_detail(
    keitaro_campaign_id: int,
    auto_fetch: bool = Query(default=True),
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> CampaignDetailOut:
    return _service(db, kt).get_campaign_detail(keitaro_campaign_id, auto_fetch=auto_fetch)


@router.post("/{keitaro_campaign_id}/fetch-streams", response_model=CampaignDetailOut)
def fetch_streams_from_kt(
    keitaro_campaign_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> CampaignDetailOut:
    return _service(db, kt).fetch_streams_from_kt(keitaro_campaign_id)


@router.delete("/{keitaro_campaign_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_campaign(
    keitaro_campaign_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> None:
    _service(db, kt).delete_campaign(keitaro_campaign_id)


# --- Stream offer & split management ---


@router.post("/{keitaro_campaign_id}/streams/{stream_kt_id}/offers", response_model=StreamOut)
def add_offer_to_stream(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    payload: StreamAddOfferIn,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).add_offer_to_stream(keitaro_campaign_id, stream_kt_id, payload.offer_id)


@router.post(
    "/{keitaro_campaign_id}/streams/{stream_kt_id}/offers/{offer_id}/remove",
    response_model=StreamOut,
)
def remove_offer_from_stream(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    offer_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).remove_offer_from_stream(keitaro_campaign_id, stream_kt_id, offer_id)


@router.post(
    "/{keitaro_campaign_id}/streams/{stream_kt_id}/offers/{offer_id}/bring-back",
    response_model=StreamOut,
)
def bring_back_offer_in_stream(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    offer_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).restore_offer_in_stream(keitaro_campaign_id, stream_kt_id, offer_id)


@router.post(
    "/{keitaro_campaign_id}/streams/{stream_kt_id}/offers/{offer_id}/toggle-pin",
    response_model=StreamOut,
)
def toggle_offer_pin(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    offer_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).toggle_offer_pin(keitaro_campaign_id, stream_kt_id, offer_id)


@router.put(
    "/{keitaro_campaign_id}/streams/{stream_kt_id}/offers/{offer_id}/share",
    response_model=StreamOut,
)
def set_offer_share(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    offer_id: int,
    payload: StreamSetShareIn,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).set_offer_share(
        keitaro_campaign_id,
        stream_kt_id,
        offer_id,
        share=payload.share,
        pin=payload.pin,
    )


@router.post(
    "/{keitaro_campaign_id}/streams/{stream_kt_id}/equalize",
    response_model=StreamOut,
)
def equalize_stream_shares(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).equalize_stream_shares(keitaro_campaign_id, stream_kt_id)


@router.post(
    "/{keitaro_campaign_id}/streams/{stream_kt_id}/push",
    response_model=StreamOut,
)
def push_stream_to_kt(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).push_stream_to_kt(keitaro_campaign_id, stream_kt_id)


@router.post(
    "/{keitaro_campaign_id}/streams/{stream_kt_id}/cancel",
    response_model=StreamOut,
)
def cancel_stream_changes(
    keitaro_campaign_id: int,
    stream_kt_id: int,
    db: Session = Depends(get_db),
    kt: KeitaroClient = Depends(get_kt_client),
) -> StreamOut:
    return _service(db, kt).cancel_stream_changes(keitaro_campaign_id, stream_kt_id)
