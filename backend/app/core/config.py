from functools import lru_cache

from pydantic import model_validator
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
