"""Tests para endpoints de administración del Rule Engine Service."""

import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from rules_service.db.models import RuleBannedCard, RuleFormat, RuleGame

# === Helpers ===


def make_game(code="mtg"):
    obj = MagicMock(spec=RuleGame)
    obj.id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    obj.code = code
    return obj


def make_format(code="standard"):
    obj = MagicMock(spec=RuleFormat)
    obj.id = uuid.UUID("00000000-0000-0000-0000-000000000010")
    obj._gf_code = code
    return obj


def make_banned_card(name="Black Lotus", ban_type="banned"):
    obj = MagicMock(spec=RuleBannedCard)
    obj.id = uuid.UUID("00000000-0000-0000-0000-000000000100")
    obj.canonical_name = name
    obj.ban_type = ban_type
    obj.reason = "Too powerful"
    obj.announced_date = date(2024, 1, 1)
    obj.effective_date = None
    return obj


# === Fixture ===


@pytest.fixture()
async def client():
    """Cliente HTTP con sesión de DB mockeada."""
    from rules_service.api.dependencies import get_db_session
    from rules_service.main import app

    mock_session = AsyncMock()
    mock_session.add = MagicMock()  # add() es síncrono en SQLAlchemy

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


# === POST /rules/admin/banned ===


class TestAddBannedCard:
    """Tests para POST /rules/admin/banned."""

    async def test_create_new_ban(self, client):
        """Ban nuevo retorna 201 con created=True."""
        game = make_game()
        fmt = make_format()

        with patch("rules_service.api.admin_routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.is_card_banned = AsyncMock(return_value=None)

            response = await client.post(
                "/rules/admin/banned",
                json={
                    "game_code": "mtg",
                    "format_code": "modern",
                    "canonical_name": "Black Lotus",
                    "ban_type": "banned",
                },
            )

        assert response.status_code == 201
        data = response.json()
        assert data["canonical_name"] == "Black Lotus"
        assert data["created"] is True
        assert data["ban_type"] == "banned"

    async def test_update_existing_ban(self, client):
        """Ban existente retorna 201 con created=False."""
        game = make_game()
        fmt = make_format()
        existing = make_banned_card("Black Lotus", "restricted")

        with patch("rules_service.api.admin_routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.is_card_banned = AsyncMock(return_value=existing)

            response = await client.post(
                "/rules/admin/banned",
                json={
                    "game_code": "mtg",
                    "format_code": "vintage",
                    "canonical_name": "Black Lotus",
                    "ban_type": "banned",
                    "reason": "Updated reason",
                },
            )

        assert response.status_code == 201
        data = response.json()
        assert data["canonical_name"] == "Black Lotus"
        assert data["created"] is False

    async def test_game_not_found(self, client):
        """Juego no encontrado retorna 404."""
        with patch("rules_service.api.admin_routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            response = await client.post(
                "/rules/admin/banned",
                json={
                    "game_code": "unknown",
                    "format_code": "standard",
                    "canonical_name": "Black Lotus",
                },
            )

        assert response.status_code == 404
        assert "unknown" in response.json()["detail"]

    async def test_format_not_found(self, client):
        """Formato no encontrado retorna 404."""
        game = make_game()

        with patch("rules_service.api.admin_routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=None)

            response = await client.post(
                "/rules/admin/banned",
                json={
                    "game_code": "mtg",
                    "format_code": "unknown_format",
                    "canonical_name": "Black Lotus",
                },
            )

        assert response.status_code == 404
        assert "unknown_format" in response.json()["detail"]

    async def test_invalid_ban_type(self, client):
        """ban_type inválido retorna 422."""
        response = await client.post(
            "/rules/admin/banned",
            json={
                "game_code": "mtg",
                "format_code": "standard",
                "canonical_name": "Black Lotus",
                "ban_type": "illegal_type",
            },
        )
        assert response.status_code == 422

    async def test_missing_required_fields(self, client):
        """Campos __REDACTADO_AUTH__s faltantes retornan 422."""
        response = await client.post(
            "/rules/admin/banned",
            json={"game_code": "mtg"},
        )
        assert response.status_code == 422

    async def test_create_ban_with_dates(self, client):
        """Ban con fechas explícitas se registra correctamente."""
        game = make_game()
        fmt = make_format()

        with patch("rules_service.api.admin_routes.RulesRepository") as mock_repo_cls:
            repo = mock_repo_cls.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.is_card_banned = AsyncMock(return_value=None)

            response = await client.post(
                "/rules/admin/banned",
                json={
                    "game_code": "mtg",
                    "format_code": "modern",
                    "canonical_name": "Hogaak, Arisen Necropolis",
                    "ban_type": "banned",
                    "reason": "Dominated tournaments",
                    "announced_date": "2019-08-26",
                    "effective_date": "2019-09-09",
                },
            )

        assert response.status_code == 201
        data = response.json()
        assert data["announced_date"] == "2019-08-26"


# === DELETE /rules/admin/banned/{ban_id} ===


class TestRemoveBannedCard:
    """Tests para DELETE /rules/admin/banned/{ban_id}."""

    async def test_remove_existing_ban(self, client):
        """Ban existente se elimina y retorna removed=True."""
        ban_id = "00000000-0000-0000-0000-000000000100"
        ban_mock = MagicMock()
        ban_mock.canonical_name = "Black Lotus"

        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = ban_mock
        client._mock_session.execute = AsyncMock(return_value=result_mock)

        response = await client.delete(f"/rules/admin/banned/{ban_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["removed"] is True
        assert "Black Lotus" in data["message"]

    async def test_ban_not_found(self, client):
        """Ban inexistente retorna removed=False."""
        ban_id = "00000000-0000-0000-0000-999999999999"

        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = None
        client._mock_session.execute = AsyncMock(return_value=result_mock)

        response = await client.delete(f"/rules/admin/banned/{ban_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["removed"] is False

    async def test_invalid_uuid(self, client):
        """UUID inválido retorna 400."""
        response = await client.delete("/rules/admin/banned/not-a-valid-uuid")
        assert response.status_code == 400

    async def test_remove_calls_session_delete(self, client):
        """El endpoint llama a session.delete() al remover."""
        ban_id = "00000000-0000-0000-0000-000000000100"
        ban_mock = MagicMock()
        ban_mock.canonical_name = "Ancestral Recall"

        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = ban_mock
        client._mock_session.execute = AsyncMock(return_value=result_mock)

        await client.delete(f"/rules/admin/banned/{ban_id}")

        client._mock_session.delete.assert_called_once_with(ban_mock)
        client._mock_session.commit.assert_called_once()


# === POST /rules/admin/sync/{game_code} ===


class TestSyncBansAdmin:
    """Tests para POST /rules/admin/sync/{game_code}."""

    async def test_sync_non_mtg_game(self, client):
        """Juego no soportado retorna error en body (200 con status=error)."""
        response = await client.post("/rules/admin/sync/pokemon")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "error"
        assert "pokemon" in data["error"]

    async def test_sync_mtg_success(self, client):
        """Sync exitoso retorna status=success con stats."""
        expected_stats = {
            "standard": {"added": 2, "removed": 0, "unchanged": 5, "errors": 0},
        }

        with patch("rules_service.api.admin_routes.ScryfallBanSync") as mock_sync_cls:
            sync = mock_sync_cls.return_value
            sync.sync_bans = AsyncMock(return_value=expected_stats)

            response = await client.post("/rules/admin/sync/mtg")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert data["stats"] == expected_stats

    async def test_sync_exception_returns_error(self, client):
        """Excepción durante sync retorna status=error."""
        with patch("rules_service.api.admin_routes.ScryfallBanSync") as mock_sync_cls:
            sync = mock_sync_cls.return_value
            sync.sync_bans = AsyncMock(side_effect=Exception("Connection refused"))

            response = await client.post("/rules/admin/sync/mtg")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "error"
        assert "Connection refused" in data["error"]

    async def test_sync_scryfall_error_dict(self, client):
        """Cuando sync_bans retorna un dict con 'error', el endpoint lo propaga."""
        with patch("rules_service.api.admin_routes.ScryfallBanSync") as mock_sync_cls:
            sync = mock_sync_cls.return_value
            sync.sync_bans = AsyncMock(return_value={"error": "Scryfall API timeout"})

            response = await client.post("/rules/admin/sync/mtg")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "error"
        assert "Scryfall API timeout" in data["error"]
