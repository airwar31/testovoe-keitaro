from fastapi import APIRouter, Depends, Query

from app.config import get_settings
from app.dependencies import get_kt_client
from app.keitaro_client import KeitaroClient
from app.schemas import (
    CatalogBootstrapOut,
    CountryOut,
    DomainOut,
    GroupOut,
    OfferOut,
    TrafficSourceOut,
)
from app.services.catalog_service import CatalogService

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("/bootstrap", response_model=CatalogBootstrapOut)
def get_catalog_bootstrap(
    refresh: bool = Query(default=False),
    kt: KeitaroClient = Depends(get_kt_client),
) -> CatalogBootstrapOut:
    service = CatalogService(kt=kt, settings=get_settings())
    return service.get_bootstrap(refresh=refresh)


@router.get("/domains", response_model=list[DomainOut])
def list_domains(
    refresh: bool = Query(default=False),
    kt: KeitaroClient = Depends(get_kt_client),
) -> list[DomainOut]:
    service = CatalogService(kt=kt, settings=get_settings())
    return service.get_domains(refresh=refresh)


@router.get("/groups", response_model=list[GroupOut])
def list_groups(
    refresh: bool = Query(default=False),
    kt: KeitaroClient = Depends(get_kt_client),
) -> list[GroupOut]:
    service = CatalogService(kt=kt, settings=get_settings())
    return service.get_groups(refresh=refresh)


@router.get("/traffic-sources", response_model=list[TrafficSourceOut])
def list_traffic_sources(
    refresh: bool = Query(default=False),
    kt: KeitaroClient = Depends(get_kt_client),
) -> list[TrafficSourceOut]:
    service = CatalogService(kt=kt, settings=get_settings())
    return service.get_traffic_sources(refresh=refresh)


@router.get("/offers", response_model=list[OfferOut])
def list_offers(
    q: str | None = Query(default=None),
    geo: str | None = Query(default=None),
    refresh: bool = Query(default=False),
    kt: KeitaroClient = Depends(get_kt_client),
) -> list[OfferOut]:
    service = CatalogService(kt=kt, settings=get_settings())
    return service.get_offers(query=q, geo=geo, refresh=refresh)


@router.get("/countries", response_model=list[CountryOut])
def list_countries(
    refresh: bool = Query(default=False),
    kt: KeitaroClient = Depends(get_kt_client),
) -> list[CountryOut]:
    service = CatalogService(kt=kt, settings=get_settings())
    return service.get_countries(refresh=refresh)
