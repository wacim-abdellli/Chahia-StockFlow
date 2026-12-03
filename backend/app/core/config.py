"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for Chahia StockFlow backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "Chahia StockFlow API"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    jwt_secret_key: str = Field(default="dev-only-override-me-before-production-32chars")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480

    database_url: str = "sqlite:///./stockflow_dev.db"
    redis_url: str = "redis://localhost:6379/0"
    storage_root: str = "./storage"
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    trusted_proxy_hosts: str = "127.0.0.1,::1"
    login_rate_limit_max_attempts: int = 12
    login_rate_limit_window_seconds: int = 300

    sage_base_url: str = ""
    sage_environment: Literal["test", "prod", "mock"] = "test"
    sage_storage_state_path: str = ""

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_length(cls, value: str) -> str:
        """Ensure JWT signing keys have sufficient length."""
        if len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long")
        return value

    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins, dropping unsafe wildcards."""
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip() and origin.strip() != "*"
        ]

    def trusted_proxy_host_set(self) -> set[str]:
        """Return set of trusted reverse-proxy IP addresses."""
        return {h.strip() for h in self.trusted_proxy_hosts.split(",") if h.strip()}

    def assert_production_safe(self) -> None:
        """Fail closed if placeholder or low-entropy secrets are used outside dev/test."""
        if self.app_env in {"staging", "production"}:
            if (
                "CHANGE_ME" in self.jwt_secret_key
                or "dev-only" in self.jwt_secret_key
                or len(set(self.jwt_secret_key)) < 12
            ):
                raise RuntimeError("Insecure JWT_SECRET_KEY configured for non-dev environment")
            if "*" in self.cors_origins:
                raise RuntimeError("Wildcard CORS_ORIGINS='*' is forbidden with credentials")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
