"""Tests para endpoints HTTP del Rule Engine Service."""

import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from rules_service.api.schemas import DeckCard
from rules_service.db.models import (
    RuleBannedCard,
    RuleFormat,
    RuleGame,
)


# === Helpers para crear objetos mock ===


def _mock(spec_class, **attrs):
    obj = MagicMock(spec=spec_class)
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


def make_game_format(code="standard", name="Standard", is_active=True):
    """Crear mock de GameFormat (mtcg-common)."""
    gf = MagicMock()
    gf.id = uuid.UUID("00000000-0000-0000-0000-00000000000f")
    gf.code = code
    gf.name = name
    gf.is_active = is_active
    return gf


def make_game(code="mtg", name="Magic: The Gathering"):
    return _mock(
        RuleGame,
        id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        code=code,
        name=name,
        active=True,
    )


def make_format(code="standard", name="Standard", **kwargs):
    """Crear mock de RuleFormat con atributos de game_format.

    Los atributos _gf_* simulan los datos que el repository agrega
    dinámicamente después del JOIN con game_format.
    """
    fmt = _mock(
        RuleFormat,
        id=uuid.UUID("00000000-0000-0000-0000-000000000010"),
        game_format_id=uuid.UUID("00000000-0000-0000-0000-00000000000f"),
        description=kwargs.get("description"),
        min_cards=kwargs.get("min_cards", 60),
        max_cards=kwargs.get("max_cards"),
        max_copies=kwargs.get("max_copies", 4),
        is_singleton=kwargs.get("is_singleton", False),
        legal_sets=kwargs.get("legal_sets"),
        banned_date_cutoff=kwargs.get("banned_date_cutoff"),
    )
    # Agregar atributos de game_format (poblados por JOIN en el repository)
    fmt._gf_code = code
    fmt._gf_name = name
    fmt._gf_is_active = kwargs.get("is_active", True)
    return fmt


def make_banned_card(format_id, name="The One Ring", ban_type="banned"):
    return _mock(
        RuleBannedCard,
        id=uuid.uuid4(),
        format_id=format_id,
        canonical_name=name,
        ban_type=ban_type,
        reason="Too powerful",
        announced_date=date(2024, 6, 24),
        effective_date=date(2024, 7, 8),
    )


# === Fixture para client con repository mockeado ===


@pytest_asyncio.fixture()
async def client():
    """Cliente HTTP con repository mockeado."""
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
        ) as c:
            c._mock_session = mock_session
            yield c
    finally:
        app.dependency_overrides.clear()


# === Tests ===


class TestHealthEndpoint:
    """Tests para GET /health."""

    async def test_health_check(self, client):
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "rules-service"
        assert data["version"] == "0.1.0"


class TestRootEndpoint:
    """Tests para GET /."""

    async def test_root(self, client):
        response = await client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert data["service"] == "rules-service"
        assert data["status"] == "running"


class TestListFormats:
    """Tests para GET /rules/{game_code}/formats."""

    async def test_list_formats_success(self, client):
        game = make_game()
        fmt = make_format(description="Cartas recientes")

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_formats_by_game_code = AsyncMock(return_value=[fmt])
            repo.get_banned_count = AsyncMock(return_value=3)

            response = await client.get("/rules/mtg/formats")

        assert response.status_code == 200
        data = response.json()
        assert data["game"] == "mtg"
        assert len(data["formats"]) == 1
        assert data["formats"][0]["code"] == "standard"
        assert data["formats"][0]["banned_count"] == 3

    async def test_list_formats_game_not_found(self, client):
        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/formats")

        assert response.status_code == 404

    async def test_list_formats_empty(self, client):
        game = make_game()

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_formats_by_game_code = AsyncMock(return_value=[])

            response = await client.get("/rules/mtg/formats")

        assert response.status_code == 200
        assert response.json()["formats"] == []


class TestGetFormatDetail:
    """Tests para GET /rules/{game_code}/formats/{format_code}."""

    async def test_format_detail_success(self, client):
        game = make_game()
        fmt = make_format(description="Standard format")

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_count = AsyncMock(return_value=12)

            response = await client.get("/rules/mtg/formats/standard")

        assert response.status_code == 200
        data = response.json()
        assert data["code"] == "standard"
        assert data["banned_count"] == 12
        assert data["is_active"] is True

    async def test_format_not_found(self, client):
        game = make_game()

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/mtg/formats/unknown")

        assert response.status_code == 404

    async def test_game_not_found_for_format(self, client):
        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/formats/standard")

        assert response.status_code == 404


class TestListBannedCards:
    """Tests para GET /rules/{game_code}/banned/{format_code}."""

    async def test_banned_list_success(self, client):
        game = make_game()
        fmt = make_format()
        banned = make_banned_card(fmt.id)

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_cards = AsyncMock(return_value=[banned])

            response = await client.get("/rules/mtg/banned/standard")

        assert response.status_code == 200
        data = response.json()
        assert data["game"] == "mtg"
        assert data["format"] == "standard"
        assert data["total"] == 1
        assert data["banned"][0]["canonical_name"] == "The One Ring"

    async def test_banned_list_empty(self, client):
        game = make_game()
        fmt = make_format()

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_cards = AsyncMock(return_value=[])

            response = await client.get("/rules/mtg/banned/standard")

        assert response.status_code == 200
        assert response.json()["total"] == 0

    async def test_banned_game_not_found(self, client):
        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/banned/standard")

        assert response.status_code == 404

    async def test_banned_format_not_found(self, client):
        game = make_game()

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/mtg/banned/unknown")

        assert response.status_code == 404


class TestGetCardLegality:
    """Tests para GET /rules/{game_code}/legality/{card_name}."""

    async def test_legality_success(self, client):
        game = make_game()

        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_card_legality = AsyncMock(return_value=[
                {
                    "format_code": "standard",
                    "format_name": "Standard",
                    "status": "legal",
                    "ban_reason": None,
                },
                {
                    "format_code": "modern",
                    "format_name": "Modern",
                    "status": "banned",
                    "ban_reason": "Too powerful",
                },
            ])

            response = await client.get("/rules/mtg/legality/The One Ring")

        assert response.status_code == 200
        data = response.json()
        assert data["card_name"] == "The One Ring"
        assert data["game"] == "mtg"
        assert len(data["legalities"]) == 2
        assert data["legalities"][0]["status"] == "legal"
        assert data["legalities"][1]["status"] == "banned"

    async def test_legality_game_not_found(self, client):
        with patch("rules_service.api.routes.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/legality/Any Card")

        assert response.status_code == 404


class TestValidateDeck:
    """Tests para POST /rules/{game_code}/validate-deck."""

    async def test_validate_deck_success(self, client):
        game = make_game()
        fmt = make_format(min_cards=60)

        with patch("rules_service.api.routes.MTGRuleValidator") as MockValidator:
            validator = MockValidator.return_value
            validator.validate = AsyncMock(return_value={
                "valid": True,
                "format": "standard",
                "game": "mtg",
                "errors": [],
                "warnings": [],
                "stats": {
                    "total_cards": 60,
                    "unique_cards": 3,
                    "main_deck_cards": 60,
                    "sideboard_cards": 0,
                    "commander": None,
                },
            })

            response = await client.post(
                "/rules/mtg/validate-deck",
                json={
                    "format_code": "standard",
                    "cards": [
                        {"canonical_name": "Lightning Bolt", "quantity": 4},
                        {"canonical_name": "Mountain", "quantity": 56},
                    ],
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is True
        assert data["format"] == "standard"
        assert data["stats"]["total_cards"] == 60

    async def test_validate_deck_with_errors(self, client):
        game = make_game()

        with patch("rules_service.api.routes.MTGRuleValidator") as MockValidator:
            validator = MockValidator.return_value
            validator.validate = AsyncMock(return_value={
                "valid": False,
                "format": "modern",
                "game": "mtg",
                "errors": [
                    {
                        "code": "BANNED_CARD",
                        "card_name": "Deathrite Shaman",
                        "message": "'Deathrite Shaman' está prohibida en Modern",
                        "severity": "error",
                        "details": {"format": "Modern"},
                    }
                ],
                "warnings": [],
                "stats": {
                    "total_cards": 30,
                    "unique_cards": 3,
                    "main_deck_cards": 30,
                    "sideboard_cards": 0,
                    "commander": None,
                },
            })

            response = await client.post(
                "/rules/mtg/validate-deck",
                json={
                    "format_code": "modern",
                    "cards": [
                        {"canonical_name": "Deathrite Shaman", "quantity": 1},
                        {"canonical_name": "Mountain", "quantity": 29},
                    ],
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is False
        assert len(data["errors"]) == 1
        assert data["errors"][0]["code"] == "BANNED_CARD"

    async def test_validate_deck_commander(self, client):
        game = make_game()

        with patch("rules_service.api.routes.MTGRuleValidator") as MockValidator:
            validator = MockValidator.return_value
            validator.validate = AsyncMock(return_value={
                "valid": True,
                "format": "commander",
                "game": "mtg",
                "errors": [],
                "warnings": [],
                "stats": {
                    "total_cards": 100,
                    "unique_cards": 100,
                    "main_deck_cards": 100,
                    "sideboard_cards": 0,
                    "commander": "Krenko, Mob Boss",
                },
            })

            response = await client.post(
                "/rules/mtg/validate-deck",
                json={
                    "format_code": "commander",
                    "cards": [
                        {
                            "canonical_name": "Krenko, Mob Boss",
                            "quantity": 1,
                            "is_commander": True,
                            "color_identity": ["R"],
                            "type_line": "Legendary Creature — Goblin Rogue",
                        },
                        {"canonical_name": "Mountain", "quantity": 99, "color_identity": []},
                    ],
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is True
        assert data["stats"]["commander"] == "Krenko, Mob Boss"

    async def test_validate_deck_invalid_request(self, client):
        """Request sin cartas devuelve error de validación."""
        response = await client.post(
            "/rules/mtg/validate-deck",
            json={
                "format_code": "standard",
                "cards": [],  # Empty cards list
            },
        )

        assert response.status_code == 422  # Validation error

    async def test_validate_deck_missing_format(self, client):
        """Request sin formato devuelve error de validación."""
        response = await client.post(
            "/rules/mtg/validate-deck",
            json={
                "cards": [{"canonical_name": "Lightning Bolt", "quantity": 4}],
            },
        )

        assert response.status_code == 422  # Validation error

    async def test_validate_deck_with_sideboard(self, client):
        game = make_game()

        with patch("rules_service.api.routes.MTGRuleValidator") as MockValidator:
            validator = MockValidator.return_value
            validator.validate = AsyncMock(return_value={
                "valid": True,
                "format": "standard",
                "game": "mtg",
                "errors": [],
                "warnings": [],
                "stats": {
                    "total_cards": 75,
                    "unique_cards": 8,
                    "main_deck_cards": 60,
                    "sideboard_cards": 15,
                    "commander": None,
                },
            })

            response = await client.post(
                "/rules/mtg/validate-deck",
                json={
                    "format_code": "standard",
                    "cards": [
                        {"canonical_name": "Lightning Bolt", "quantity": 4},
                        {"canonical_name": "Mountain", "quantity": 56},
                        {"canonical_name": "Shatter", "quantity": 4, "is_sideboard": True},
                        {"canonical_name": "Disenchant", "quantity": 4, "is_sideboard": True},
                        {"canonical_name": "Pyroblast", "quantity": 3, "is_sideboard": True},
                        {"canonical_name": "Red Elemental Blast", "quantity": 4, "is_sideboard": True},
                    ],
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["stats"]["sideboard_cards"] == 15
