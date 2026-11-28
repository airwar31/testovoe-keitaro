import httpx
import pytest

from app.config import Settings
from app.keitaro_client import KeitaroApiError, KeitaroClient


def test_keitaro_client_sends_api_key_and_custom_user_agent() -> None:
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        return httpx.Response(200, json=[{"id": 1813, "name": "kt-emulator.test"}])

    settings = Settings(
        keitaro_base_url="https://keitaro-for-tests.etolegko.com",
        keitaro_api_key="secret-test-key",
    )
    mock_http = httpx.Client(
        base_url=settings.keitaro_api_url,
        transport=httpx.MockTransport(handler),
        headers={
            "Api-Key": settings.keitaro_api_key,
            "User-Agent": "KeitaroWrapper/1.0",
        },
    )
    client = KeitaroClient(settings=settings, client=mock_http)
    domains = client.get_domains()

    assert domains == [{"id": 1813, "name": "kt-emulator.test"}]
    assert captured_headers["api-key"] == "secret-test-key"
    assert "KeitaroWrapper" in captured_headers["user-agent"]


def test_keitaro_client_raises_structured_error_on_http_failure() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Campaign not found"})

    settings = Settings(keitaro_api_key="test-key")
    mock_http = httpx.Client(base_url=settings.keitaro_api_url, transport=httpx.MockTransport(handler))
    client = KeitaroClient(settings=settings, client=mock_http)

    with pytest.raises(KeitaroApiError) as exc_info:
        client.get_campaign(999999)

    assert exc_info.value.status_code == 404
    assert "Campaign not found" in exc_info.value.message
