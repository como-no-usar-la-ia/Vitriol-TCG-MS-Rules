"""Tests de disponibilidad de base de datos en el startup (VIT-67)."""

import os

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from rules_service.database import wait_for_database


async def test_wait_for_database_responde_true_con_postgresql_real():
    """Éxito: la DB está disponible → True sin reintentos extra."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL no definida (requiere PostgreSQL de test)")

    engine = create_async_engine(url)
    try:
        resultado = await wait_for_database(engine, max_attempts=2, base_delay=0.05)
        assert resultado is True
    finally:
        await engine.dispose()


async def test_wait_for_database_agota_reintentos_con_db_inaccesible():
    """PostgreSQL caído: agota los intentos y devuelve False sin lanzar excepción."""
    engine = create_async_engine(
        "postgresql+asyncpg://mtcg:pass@127.0.0.1:54399/no_existe"
    )
    try:
        resultado = await wait_for_database(engine, max_attempts=3, base_delay=0.01)
        assert resultado is False
    finally:
        await engine.dispose()


async def test_wait_for_database_un_intento_con_db_inaccesible_devuelve_false():
    """Con un solo intento: devuelve False sin backoff y sin excepción."""
    engine = create_async_engine(
        "postgresql+asyncpg://mtcg:pass@127.0.0.1:54399/no_existe"
    )
    try:
        resultado = await wait_for_database(engine, max_attempts=1, base_delay=0.01)
        assert resultado is False
    finally:
        await engine.dispose()
