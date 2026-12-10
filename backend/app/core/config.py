"""Environment-based application configuration."""
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "insecure-dev-secret-change-me-0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "SPIN & SPEAK API"
    app_version: str = "1.0.0"
    app_env: str = "development"  # development | production | test
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    # Interactive docs are public API reference; set false to hide in production.
    docs_enabled: bool = True

    database_url: str = (
        "postgresql+asyncpg://spin:spin_dev_password@localhost:5432/spin_speak"
    )
    test_database_url: str = (
        "postgresql+asyncpg://spin:spin_dev_password@localhost:5432/spin_speak_test"
    )
    # Optional separate, schema-owning role used only by Alembic and the seed
    # script, so the running API can use a role limited to SELECT/INSERT/
    # UPDATE/DELETE. Falls back to DATABASE_URL when unset.
    migration_database_url: str | None = None
    db_pool_size: int = 10
    db_max_overflow: int = 10

    jwt_secret: str = _DEV_SECRET
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "spin-speak-api"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30

    # Comma-separated list of allowed browser origins.
    cors_origins: str = "http://localhost:5173"

    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 10

    # Business rules
    min_session_duration_seconds: int = 30
    max_session_duration_seconds: int = 1800
    no_repeat_window: int = 40  # most recent distinct topics excluded from random picks
    wildcard_weight: float = 2.0  # weight of Wildcard-difficulty topics in wildcard mode

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def ddl_database_url(self) -> str:
        return self.migration_database_url or self.database_url

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def _validate_production(self) -> "Settings":
        if self.jwt_algorithm not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be one of HS256, HS384, HS512")
        if self.app_env == "production":
            if self.jwt_secret == _DEV_SECRET or len(self.jwt_secret) < 32:
                raise ValueError(
                    "JWT_SECRET must be set to a random value of at least 32 "
                    "characters in production"
                )
            if "*" in self.cors_origin_list:
                raise ValueError("CORS_ORIGINS must not contain '*' in production")
            if self.app_debug:
                raise ValueError("APP_DEBUG must be false in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
