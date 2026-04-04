"""Tests para endpoints HTTP del Rule Engine Service."""

import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from rules_service.db.models import RuleBannedCard
from tests.conftest import make_format, make_game

# === Helpers locales ===


def _mock(spec_class, **attrs):
    obj = MagicMock(spec=spec_class)
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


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

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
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
        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/formats")

        assert response.status_code == 404

    async def test_list_formats_empty(self, client):
        game = make_game()

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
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

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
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

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/mtg/formats/unknown")

        assert response.status_code == 404

    async def test_game_not_found_for_format(self, client):
        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/formats/standard")

        assert response.status_code == 404


class TestListBannedCards:
    """Tests para GET /rules/{game_code}/banned/{format_code}."""

    async def test_banned_list_success(self, client):
        game = make_game()
        fmt = make_format()
        banned = make_banned_card(fmt.id)

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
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

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_cards = AsyncMock(return_value=[])

            response = await client.get("/rules/mtg/banned/standard")

        assert response.status_code == 200
        assert response.json()["total"] == 0

    async def test_banned_game_not_found(self, client):
        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/banned/standard")

        assert response.status_code == 404

    async def test_banned_format_not_found(self, client):
        game = make_game()

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/mtg/banned/unknown")

        assert response.status_code == 404


class TestGetCardLegality:
    """Tests para GET /rules/{game_code}/legality/{card_name}."""

    async def test_legality_success(self, client):
        game = make_game()

        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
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
        with patch("rules_service.api.routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.get("/rules/unknown/legality/Any Card")

        assert response.status_code == 404


def _mock_validator_repo(game=None, fmt=None, banned=None, restricted=None, constraints=None):
    """Contexto de patch para RulesRepository dentro del validator.

    Permite testear el flujo HTTP → validator → response sin mockear el validator completo.
    """
    return patch("rules_service.services.validator.RulesRepository",
                 **{"return_value.get_game_by_code": AsyncMock(return_value=game or make_game()),
                    "return_value.get_format_by_code": AsyncMock(return_value=fmt or make_format()),
                    "return_value.get_banned_card_names": AsyncMock(return_value=banned or set()),
                    "return_value.get_restricted_card_names": AsyncMock(return_value=restricted or set()),
                    "return_value.get_card_limits_dict": AsyncMock(return_value={}),
                    "return_value.get_format_constraints_dict": AsyncMock(return_value=constraints or {})})


class TestValidateDeck:
    """Tests para POST /rules/{game_code}/validate-deck.

    Usan el validator real con RulesRepository mockeado para testear el flujo completo
    HTTP → deserialización → validación → serialización → response.
    """

    async def test_validate_deck_success(self, client):
        """Mazo válido: 200, valid=True, stats correctas."""
        with _mock_validator_repo():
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
        assert data["game"] == "mtg"
        assert data["stats"]["total_cards"] == 60

    async def test_validate_deck_with_banned_card(self, client):
        """Carta baneada: valid=False con error BANNED_CARD."""
        with _mock_validator_repo(banned={"Deathrite Shaman"}):
            response = await client.post(
                "/rules/mtg/validate-deck",
                json={
                    "format_code": "modern",
                    "cards": [
                        {"canonical_name": "Deathrite Shaman", "quantity": 1},
                        {"canonical_name": "Mountain", "quantity": 59},
                    ],
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert data["valid"] is False
        assert any(e["code"] == "BANNED_CARD" for e in data["errors"])

    async def test_validate_deck_game_code_passed_correctly(self, client):
        """El game_code del path se pasa correctamente al validator."""
        with patch("rules_service.services.validator.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)  # game not found
            repo.get_format_by_code = AsyncMock(return_value=make_format())
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            response = await client.post(
                "/rules/lairen/validate-deck",
                json={
                    "format_code": "standard",
                    "cards": [{"canonical_name": "Some Card", "quantity": 60}],
                },
            )

        assert response.status_code == 200
        data = response.json()
        # game_code "lairen" se pasó al validator → GAME_NOT_FOUND porque no existe en mock
        assert any(e["code"] == "GAME_NOT_FOUND" for e in data["errors"])

    async def test_validate_deck_commander_flow(self, client):
        """Flujo Commander completo: commander se reporta en stats."""
        fmt = make_format(
            code="commander", name="Commander",
            min_cards=100, max_cards=100, is_singleton=True, max_copies=1,
        )
        constraints = {
            "color_identity": {"enabled": True},
            "commander_required": {"enabled": True},
        }
        with _mock_validator_repo(fmt=fmt, constraints=constraints):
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
        """Request sin cartas devuelve error de validación 422."""
        response = await client.post(
            "/rules/mtg/validate-deck",
            json={"format_code": "standard", "cards": []},
        )
        assert response.status_code == 422

    async def test_validate_deck_missing_format(self, client):
        """Request sin format_code devuelve error de validación 422."""
        response = await client.post(
            "/rules/mtg/validate-deck",
            json={"cards": [{"canonical_name": "Lightning Bolt", "quantity": 4}]},
        )
        assert response.status_code == 422

    async def test_validate_deck_with_sideboard(self, client):
        """Sideboard se refleja en stats.sideboard_cards."""
        with _mock_validator_repo():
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
        assert data["stats"]["main_deck_cards"] == 60
