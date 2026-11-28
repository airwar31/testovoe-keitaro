from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Keitaro Wrapper"
    keitaro_base_url: str = Field(
        default="https://keitaro-for-tests.etolegko.com",
        description="Base URL of Keitaro instance without /admin_api/v1 suffix",
    )
    keitaro_api_key: str = Field(default="", description="Keitaro Admin API key")
    keitaro_timeout_seconds: float = Field(default=20.0, ge=1.0)
    database_url: str = Field(default="sqlite:///./keitaro_wrapper.db")
    default_campaign_prefix: str = Field(default="test_chernoklinov_")
    catalog_cache_ttl_seconds: int = Field(default=300, ge=0)

    @property
    def keitaro_api_url(self) -> str:
        return f"{self.keitaro_base_url.rstrip('/')}/admin_api/v1"

    def campaign_admin_url(self, keitaro_campaign_id: int) -> str:
        return f"{self.keitaro_base_url.rstrip('/')}/admin/#!/campaign.editor/{keitaro_campaign_id}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
