"""Tests para el repository del Rule Engine Service."""

import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest

from rules_service.db.models import (
    RuleBannedCard,
    RuleCardLimit,
    RuleFormat,
    RuleGame,
)
from rules_service.db.repository import RulesRepository


@pytest.fixture
def repo(mock_session):
    """Repository con sesión mockeada."""
    return RulesRepository(mock_session)


def _mock_scalar_one_or_none(obj):
    """Helper para mockear result.scalar_one_or_none()."""
    result = MagicMock()
    result.scalar_one_or_none.return_value = obj
    return result


def _mock_scalars_all(items):
    """Helper para mockear result.scalars().all()."""
    result = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = items
    result.scalars.return_value = scalars
    return result


def _mock_scalar_one(value):
    """Helper para mockear result.scalar_one()."""
    result = MagicMock()
    result.scalar_one.return_value = value
    return result


def _mock_first_row(fmt, gf_code, gf_name, gf_is_active):
    """Helper para mockear result.first() con datos de game_format."""
    row = MagicMock()
    row.__getitem__ = lambda self, idx: fmt if idx == 0 else None
    row.gf_code = gf_code
    row.gf_name = gf_name
    row.gf_is_active = gf_is_active
    # Simular tuple access
    row.__iter__ = lambda self: iter([fmt])
    return row


class TestGetGameByCode:
    """Tests para get_game_by_code."""

    async def test_game_found(self, repo, mock_session, sample_game):
        mock_session.execute.return_value = _mock_scalar_one_or_none(sample_game)
        result = await repo.get_game_by_code("mtg")
        assert result is not None
        assert result.code == "mtg"

    async def test_game_not_found(self, repo, mock_session):
        mock_session.execute.return_value = _mock_scalar_one_or_none(None)
        result = await repo.get_game_by_code("unknown")
        assert result is None

    async def test_code_lowercased(self, repo, mock_session, sample_game):
        mock_session.execute.return_value = _mock_scalar_one_or_none(sample_game)
        await repo.get_game_by_code("MTG")
        mock_session.execute.assert_called_once()


class TestGetFormatsByGameCode:
    """Tests para get_formats_by_game_code."""

    async def test_formats_found(self, repo, mock_session, sample_format):
        # Mock para el resultado del JOIN con columnas específicas
        row = MagicMock()
        row.__getitem__ = lambda self, idx: sample_format if idx == 0 else None
        row.gf_code = "standard"
        row.gf_name = "Standard"
        row.gf_is_active = True

        result = MagicMock()
        result.__iter__ = lambda self: iter([row])
        mock_session.execute.return_value = result

        formats = await repo.get_formats_by_game_code("mtg")
        assert len(formats) == 1
        # Verificar que el atributo _gf_* fue agregado
        assert formats[0]._gf_code == "standard"

    async def test_no_formats(self, repo, mock_session):
        result = MagicMock()
        result.__iter__ = lambda self: iter([])
        mock_session.execute.return_value = result

        formats = await repo.get_formats_by_game_code("unknown")
        assert len(formats) == 0


class TestGetFormatByCode:
    """Tests para get_format_by_code."""

    async def test_format_found(self, repo, mock_session, sample_format):
        # Mock para el resultado del JOIN
        row = MagicMock()
        row.__getitem__ = lambda self, idx: sample_format if idx == 0 else None
        row.gf_code = "standard"
        row.gf_name = "Standard"
        row.gf_is_active = True
        row.first.return_value = row

        mock_session.execute.return_value = row

        result = await repo.get_format_by_code("mtg", "standard")
        assert result is not None
        # Verificar que el atributo _gf_* fue agregado
        assert result._gf_code == "standard"

    async def test_format_not_found(self, repo, mock_session):
        result = MagicMock()
        result.first.return_value = None
        mock_session.execute.return_value = result

        result = await repo.get_format_by_code("mtg", "unknown")
        assert result is None


class TestGetBannedCards:
    """Tests para get_banned_cards."""

    async def test_banned_cards_found(self, repo, mock_session, sample_banned_card):
        mock_session.execute.return_value = _mock_scalars_all([sample_banned_card])
        result = await repo.get_banned_cards(sample_banned_card.format_id)
        assert len(result) == 1
        assert result[0].canonical_name == "The One Ring"

    async def test_no_banned_cards(self, repo, mock_session):
        mock_session.execute.return_value = _mock_scalars_all([])
        result = await repo.get_banned_cards(uuid.uuid4())
        assert len(result) == 0


class TestGetBannedCount:
    """Tests para get_banned_count."""

    async def test_count(self, repo, mock_session):
        mock_session.execute.return_value = _mock_scalar_one(5)
        result = await repo.get_banned_count(uuid.uuid4())
        assert result == 5

    async def test_zero_count(self, repo, mock_session):
        mock_session.execute.return_value = _mock_scalar_one(0)
        result = await repo.get_banned_count(uuid.uuid4())
        assert result == 0


class TestIsCardBanned:
    """Tests para is_card_banned."""

    async def test_card_is_banned(self, repo, mock_session, sample_banned_card):
        mock_session.execute.return_value = _mock_scalar_one_or_none(sample_banned_card)
        result = await repo.is_card_banned(
            sample_banned_card.format_id, "The One Ring"
        )
        assert result is not None
        assert result.ban_type == "banned"

    async def test_card_is_not_banned(self, repo, mock_session):
        mock_session.execute.return_value = _mock_scalar_one_or_none(None)
        result = await repo.is_card_banned(uuid.uuid4(), "Lightning Bolt")
        assert result is None


class TestGetCardLimit:
    """Tests para get_card_limit."""

    async def test_limit_found(self, repo, mock_session, sample_card_limit):
        mock_session.execute.return_value = _mock_scalar_one_or_none(sample_card_limit)
        result = await repo.get_card_limit(
            sample_card_limit.format_id, "Seven Dwarves"
        )
        assert result is not None
        assert result.max_copies == 7

    async def test_no_limit(self, repo, mock_session):
        mock_session.execute.return_value = _mock_scalar_one_or_none(None)
        result = await repo.get_card_limit(uuid.uuid4(), "Lightning Bolt")
        assert result is None


class TestGetCardLegality:
    """Tests para get_card_legality."""

    async def test_legal_in_all_formats(self, repo, mock_session, sample_format):
        # Mock para get_formats_by_game_code
        row = MagicMock()
        row.__getitem__ = lambda self, idx: sample_format if idx == 0 else None
        row.gf_code = "standard"
        row.gf_name = "Standard"
        row.gf_is_active = True

        formats_result = MagicMock()
        formats_result.__iter__ = lambda self: iter([row])

        # Mock para is_card_banned
        banned_result = MagicMock()
        banned_result.scalar_one_or_none.return_value = None

        mock_session.execute.side_effect = [formats_result, banned_result]

        result = await repo.get_card_legality("mtg", "Lightning Bolt")
        assert len(result) == 1
        assert result[0]["status"] == "legal"
        assert result[0]["format_code"] == "standard"

    async def test_banned_in_format(self, repo, mock_session, sample_format, sample_banned_card):
        # Mock para get_formats_by_game_code
        row = MagicMock()
        row.__getitem__ = lambda self, idx: sample_format if idx == 0 else None
        row.gf_code = "standard"
        row.gf_name = "Standard"
        row.gf_is_active = True

        formats_result = MagicMock()
        formats_result.__iter__ = lambda self: iter([row])

        # Mock para is_card_banned
        banned_result = MagicMock()
        banned_result.scalar_one_or_none.return_value = sample_banned_card

        mock_session.execute.side_effect = [formats_result, banned_result]

        result = await repo.get_card_legality("mtg", "The One Ring")
        assert len(result) == 1
        assert result[0]["status"] == "banned"
        assert result[0]["ban_reason"] == "Too dominant in midrange decks"

    async def test_no_formats(self, repo, mock_session):
        result = MagicMock()
        result.__iter__ = lambda self: iter([])
        mock_session.execute.return_value = result

        result = await repo.get_card_legality("unknown", "Any Card")
        assert len(result) == 0
