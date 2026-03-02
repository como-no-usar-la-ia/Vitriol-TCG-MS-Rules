"""Configuración del Rule Engine Service."""

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from mtcg_common.config import BaseServiceSettings


class Settings(BaseServiceSettings):
    """Rule Engine Service settings."""

    model_config = SettingsConfigDict(
        env_prefix="RULES_",
        env_file=".env",
        extra="ignore",
    )

    # Database - lee de DATABASE_URL env var
    database_url: str = Field(
        default_factory=lambda: os.environ.get(
            "DATABASE_URL",
            "postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg"
        ),
        description="PostgreSQL connection URL with async driver",
    )

    # HTTP API - lee de RULES_API_PORT env var
    api_port: int = Field(
        default_factory=lambda: int(os.environ.get("RULES_API_PORT", "8007")),
        description="Rules service API port",
    )

    # Servicio
    service_name: str = "rules-service"

    # Logging format
    log_format: Literal["json", "text"] = Field(
        default_factory=lambda: os.environ.get("RULES_LOG_FORMAT", "json"),
        description="Log format (json or text)",
    )

    # Observability
    environment: str = Field(
        default_factory=lambda: os.environ.get("ENVIRONMENT", "development"),
        description="Environment (development, staging, production)",
    )

    # HTTP timeout
    http_timeout: int = Field(
        default_factory=lambda: int(os.environ.get("RULES_HTTP_TIMEOUT", "10")),
        description="HTTP request timeout in seconds",
    )

    def get_nats_client_id(self) -> str:
        """NATS client ID para el servicio."""
        return super().get_nats_client_id(service_name="rules")


@lru_cache
def get_settings() -> Settings:
    """Obtener instancia cacheada de settings."""
    return Settings()
