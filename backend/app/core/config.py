from functools import lru_cache
from typing import Any

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-insecure-secret-change-me-in-production"


class Settings(BaseSettings):
    """All configuration comes from environment variables prefixed with DEVNEX_."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="DEVNEX_", extra="ignore")

    app_name: str = "DevNex"
    environment: str = "development"  # development | test | production

    database_url: str = "postgresql+asyncpg://devnex:devnex@localhost:5432/devnex"
    database_echo: bool = False
    redis_url: str | None = "redis://localhost:6379/0"

    jwt_secret: str = DEV_SECRET
    access_token_minutes: int = 15
    refresh_token_days: int = 14

    cors_origins: list[str] = ["http://localhost:5173"]
    github_token: str | None = None

    # Where users open the app. OAuth callback URLs are built from it.
    # Render sets RENDER_EXTERNAL_URL on its own.
    public_url: str = Field(
        default="http://localhost:5173",
        validation_alias=AliasChoices("DEVNEX_PUBLIC_URL", "RENDER_EXTERNAL_URL"),
    )
    # Encrypts stored GitHub/Discord tokens. Falls back to a key derived from jwt_secret.
    token_encryption_key: str | None = None

    github_client_id: str | None = None
    github_client_secret: str | None = None
    # "public_repo" covers public repositories only; use "repo" to include private ones.
    github_scopes: str = "read:user public_repo"

    discord_client_id: str | None = None
    discord_client_secret: str | None = None
    # Discord only lets bots read and send channel messages, so chat goes through one.
    discord_bot_token: str | None = None

    # Any SMTP provider. Port 465 uses TLS from the start, other ports upgrade with STARTTLS.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = True
    email_from: str | None = None  # e.g. "DevNex <hello@example.com>"

    # Help browsers find a route to each other for voice. People behind strict firewalls also
    # need a TURN server here: {"urls": "turn:...", "username": "...", "credential": "..."}
    ice_servers: list[dict[str, Any]] = [{"urls": "stun:stun.l.google.com:19302"}]

    # Built React app to serve from the API (single-service deploys). Ignored if missing.
    static_dir: str = "static"

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, v: str) -> str:
        # Hosting providers hand out postgres:// URLs; we need the asyncpg driver.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+asyncpg://" + v[len(prefix) :]
        return v

    @field_validator("public_url")
    @classmethod
    def _no_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        if self.is_production and self.jwt_secret == DEV_SECRET:
            raise ValueError("DEVNEX_JWT_SECRET must be set in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
