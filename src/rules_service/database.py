"""Conexión a base de datos para Rule Engine Service."""

import asyncio
import logging
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from rules_service.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base declarativa para modelos del Rule Engine."""
    pass


_settings = get_settings()
_engine = None
_async_session_maker = None


def init_db() -> None:
    """Inicializar engine de base de datos."""
    global _engine, _async_session_maker

    _engine = create_async_engine(
        _settings.database_url,
        echo=_settings.log_level == "DEBUG",
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
    )

    _async_session_maker = async_sessionmaker(
        _engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


async def wait_for_database(
    engine: AsyncEngine | None = None,
    max_attempts: int = 5,
    base_delay: float = 1.0,
) -> bool:
    """Verificar disponibilidad de PostgreSQL con reintentos y backoff exponencial.

    Devuelve True si la DB respondió; False si se agotaron los intentos.
    Nunca lanza: el startup no debe morir si PostgreSQL tarda en levantarse.
    """
    target = engine if engine is not None else _engine
    if target is None:
        init_db()
        target = _engine

    for attempt in range(1, max_attempts + 1):
        try:
            async with target.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except (OSError, DBAPIError) as exc:
            if attempt == max_attempts:
                break
            delay = base_delay * (2 ** (attempt - 1))
            logger.warning(
                "PostgreSQL no disponible (intento %d/%d): %s. Reintentando en %.1fs",
                attempt,
                max_attempts,
                exc,
                delay,
            )
            await asyncio.sleep(delay)

    return False


@asynccontextmanager
async def get_session():
    """Obtener sesión de base de datos."""
    if _async_session_maker is None:
        init_db()

    async with _async_session_maker() as session:
        yield session


async def close_db() -> None:
    """Cerrar conexiones de base de datos."""
    global _engine, _async_session_maker
    if _engine:
        await _engine.dispose()
        _engine = None
        _async_session_maker = None
