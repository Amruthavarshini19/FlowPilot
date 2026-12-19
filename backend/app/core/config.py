from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (or a .env file in development)."""

    # env_ignore_empty: a blank line like `SECRET_KEY=` in .env means "not set", so the default applies.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    app_name: str = "FlowPilot"
    version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"

    # Public URL of the web app: used in emails (verification links, invites).
    frontend_url: str = "http://localhost:5173"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    database_url: str = "postgresql+psycopg://flowpilot:flowpilot@localhost:5432/flowpilot"
    redis_url: str = "redis://localhost:6379/0"

    # Signs login tokens. Must be overridden outside development.
    secret_key: SecretStr = SecretStr("dev-only-insecure-secret-change-me-before-deploying")
    # Encrypts stored connection credentials (Phase 4).
    encryption_key: SecretStr | None = None

    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = False
    mail_from: str = "FlowPilot <no-reply@flowpilot.local>"

    # Public address of this API, used in webhook URLs shown to users.
    public_url: str = "http://localhost:5173"
    # Let HTTP steps call private/local network addresses (off in production to prevent SSRF).
    http_allow_private_hosts: bool = False

    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Overridable so tests can point at a local fake; never change in normal use.
    google_token_url: str = "https://oauth2.googleapis.com/token"
    google_sheets_api: str = "https://sheets.googleapis.com/v4"
    slack_api_base: str = "https://hooks.slack.com"  # tests point this at a local stand-in

    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if (
        settings.is_production
        and settings.secret_key.get_secret_value() == "dev-only-insecure-secret-change-me-before-deploying"
    ):
        raise RuntimeError("SECRET_KEY must be set in production")
    return settings
