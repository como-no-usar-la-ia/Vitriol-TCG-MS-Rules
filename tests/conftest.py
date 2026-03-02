"""Fixtures de test para Rule Engine Service."""

import uuid
from collections.abc import AsyncGenerator
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from rules_service.db.models import (
    RuleBannedCard,
    RuleCardLimit,
    RuleFormat,
    RuleFormatConstraint,
    RuleGame,
)


def utc_now() -> datetime:
    """Timestamp UTC naive para PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _make_mock(spec_class, **attrs):
    """Crear mock con spec de modelo SQLAlchemy."""
    obj = MagicMock(spec=spec_class)
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


# === Objetos de ejemplo ===


@pytest.fixture
def sample_game():
    """Juego de ejemplo (MTG)."""
    return _make_mock(
        RuleGame,
        id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        code="mtg",
        name="Magic: The Gathering",
        active=True,
    )


@pytest.fixture
def sample_format(sample_game):
    """Formato de ejemplo (Standard)."""
    return _make_mock(
        RuleFormat,
        id=uuid.UUID("00000000-0000-0000-0000-000000000010"),
        game_id=sample_game.id,
        code="standard",
        name="Standard",
        description="Cartas de los últimos 2 años",
        min_cards=60,
        max_cards=None,
        max_copies=4,
        is_singleton=False,
        is_active=True,
        legal_sets=None,
        banned_date_cutoff=None,
    )


@pytest.fixture
def sample_commander_format(sample_game):
    """Formato Commander de ejemplo."""
    return _make_mock(
        RuleFormat,
        id=uuid.UUID("00000000-0000-0000-0000-000000000020"),
        game_id=sample_game.id,
        code="commander",
        name="Commander",
        description="Formato multiplayer 100 cartas singleton",
        min_cards=100,
        max_cards=100,
        max_copies=1,
        is_singleton=True,
        is_active=True,
        legal_sets=None,
        banned_date_cutoff=None,
    )


@pytest.fixture
def sample_banned_card(sample_format):
    """Carta prohibida de ejemplo."""
    return _make_mock(
        RuleBannedCard,
        id=uuid.UUID("00000000-0000-0000-0000-000000000100"),
        format_id=sample_format.id,
        canonical_name="The One Ring",
        ban_type="banned",
        reason="Too dominant in midrange decks",
        announced_date=date(2024, 6, 24),
        effective_date=date(2024, 7, 8),
    )


@pytest.fixture
def sample_card_limit(sample_format):
    """Límite de copias de ejemplo."""
    return _make_mock(
        RuleCardLimit,
        id=uuid.UUID("00000000-0000-0000-0000-000000000200"),
        format_id=sample_format.id,
        canonical_name="Seven Dwarves",
        max_copies=7,
        reason="Card text allows up to 7 copies",
    )


@pytest.fixture
def sample_constraint(sample_commander_format):
    """Constraint de ejemplo (Commander color identity)."""
    return _make_mock(
        RuleFormatConstraint,
        id=uuid.UUID("00000000-0000-0000-0000-000000000300"),
        format_id=sample_commander_format.id,
        constraint_type="color_identity",
        constraint_value={"enabled": True},
        created_at=utc_now(),
    )


# === Mock de sesión de DB ===


@pytest.fixture
def mock_session():
    """Sesión de DB mockeada."""
    return AsyncMock()


# === HTTP Client para tests de API ===


@pytest_asyncio.fixture()
async def http_client() -> AsyncGenerator[AsyncClient, None]:
    """Cliente HTTP para tests de endpoints."""
    from rules_service.api.dependencies import get_db_session
    from rules_service.main import app

    mock_session = AsyncMock()

    async def override_get_db_session():
        yield mock_session

    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            client._mock_session = mock_session
            yield client
    finally:
        app.dependency_overrides.clear()
