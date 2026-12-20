from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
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
    # "smtp" (Gmail, or the local test inbox) or "brevo" (HTTPS API: for hosts that block SMTP ports, like
    # Render's free plan). MAIL_FROM's address must be a verified sender in Brevo.
    email_provider: Literal["smtp", "brevo"] = "smtp"
    brevo_api_key: SecretStr | None = None
    brevo_api_base: str = "https://api.brevo.com/v3"  # tests point this at a local stand-in

    # Database connections per process (API, and the worker). Small hosted databases allow few connections.
    db_pool_size: int = 10
    db_max_overflow: int = 10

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
    groq_base_url: str = "https://api.groq.com/openai/v1"  # tests point this at a local stand-in
    # The main model. If Groq retires it, FlowPilot picks the best available one from GROQ_FALLBACK_MODELS.
    groq_model: str = "llama-3.3-70b-versatile"
    groq_fallback_models: list[str] = Field(default_factory=lambda: [
        "openai/gpt-oss-120b", "llama-3.3-70b-versatile", "moonshotai/kimi-k2-instruct",
        "meta-llama/llama-4-maverick-17b-128e-instruct", "openai/gpt-oss-20b", "llama-3.1-8b-instant",
    ])  # fmt: skip

    # Razorpay (plan payments). Test keys start with rzp_test_; nothing is charged in test mode.
    razorpay_key_id: str | None = None
    razorpay_key_secret: SecretStr | None = None
    razorpay_api_base: str = "https://api.razorpay.com/v1"  # tests point this at a local stand-in

    # Bearer token for /api/v1/health/metrics (platform metrics). Required in production.
    metrics_token: SecretStr | None = None

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        """Accept connection strings exactly as hosts show them (postgres:// or postgresql://)."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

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
