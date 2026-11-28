from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.keitaro_client import KeitaroApiError
from app.routers import campaigns, catalog
from app.services.campaign_service import DomainNotFoundError
from app.services.share_math import ShareValidationError

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Keitaro Campaign Creator and Stream Offer Split Editor",
)


@app.exception_handler(ShareValidationError)
def handle_share_validation_error(_request: Request, exc: ShareValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(DomainNotFoundError)
def handle_domain_not_found(_request: Request, exc: DomainNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ValueError)
def handle_value_error(_request: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(KeitaroApiError)
def handle_keitaro_error(_request: Request, exc: KeitaroApiError) -> JSONResponse:
    http_status = exc.status_code if 400 <= exc.status_code < 600 else 502
    return JSONResponse(
        status_code=http_status,
        content={"detail": exc.message, "keitaro_detail": exc.detail},
    )


@app.get("/api/health", tags=["health"])
def healthcheck() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "keitaro_base_url": settings.keitaro_base_url,
        "api_key_configured": bool(settings.keitaro_api_key),
    }


app.include_router(catalog.router)
app.include_router(campaigns.router)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _serve_spa() -> FileResponse:
    return FileResponse(str(TEMPLATES_DIR / "index.html"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        '<rect width="32" height="32" rx="6" fill="#0f172a"/>'
        '<text x="16" y="21" font-family="Arial,sans-serif" font-size="14" '
        'font-weight="bold" text-anchor="middle" fill="#22c55e">KT</text></svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/", include_in_schema=False)
def spa_root() -> FileResponse:
    return _serve_spa()


@app.get("/create", include_in_schema=False)
def spa_create() -> FileResponse:
    return _serve_spa()


@app.get("/campaigns", include_in_schema=False)
def spa_campaigns() -> FileResponse:
    return _serve_spa()


@app.get("/campaigns/{keitaro_campaign_id}", include_in_schema=False)
@app.get("/campaigns/{keitaro_campaign_id}/keitaro-streams", include_in_schema=False)
def spa_campaign_editor(keitaro_campaign_id: int) -> FileResponse:  # noqa: ARG001
    return _serve_spa()
