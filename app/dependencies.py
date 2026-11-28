from app.config import Settings, get_settings
from app.keitaro_client import KeitaroClient


def get_kt_client() -> KeitaroClient:
    """Dependency providing a configured Keitaro Admin API client."""
    settings: Settings = get_settings()
    return KeitaroClient(settings=settings)
