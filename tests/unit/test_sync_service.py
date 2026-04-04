"""Tests para ScryfallBanSync — sincronización de bans desde Scryfall API."""

import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

from rules_service.services.sync_service import ScryfallBanSync

# === Helpers ===


def make_game(code="mtg"):
    game = MagicMock()
    game.id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    game.code = code
    return game


def make_format(code="standard"):
    fmt = MagicMock()
    fmt.id = uuid.UUID("00000000-0000-0000-0000-000000000010")
    fmt._gf_code = code
    return fmt


def make_banned_card_obj(name="Black Lotus"):
    obj = MagicMock()
    obj.canonical_name = name
    return obj


def make_http_response(status_code=200, json_data=None):
    """Mock de httpx.Response."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data or {}
    if status_code >= 400:
        resp.raise_for_status.side_effect = Exception(f"HTTP {status_code}")
    else:
        resp.raise_for_status = MagicMock()
    return resp


def make_sync_service():
    """Instanciar ScryfallBanSync con settings y sesión mockeados."""
    mock_session = AsyncMock()
    mock_session.add = MagicMock()

    settings_mock = MagicMock()
    settings_mock.scryfall_api_url = "https://api.scryfall.com"
    settings_mock.http_timeout = 10

    with patch("rules_service.services.sync_service.get_settings", return_value=settings_mock):
        service = ScryfallBanSync(mock_session)

    return service, mock_session


# === Tests de sync_bans (método principal) ===


class TestSyncBans:
    """Tests para ScryfallBanSync.sync_bans()."""

    async def test_sync_non_mtg_returns_error(self):
        """Juegos no MTG retornan error sin hacer requests HTTP."""
        service, _ = make_sync_service()
        result = await service.sync_bans("pokemon")
        assert "error" in result
        assert "pokemon" in result["error"]

    async def test_sync_game_not_found_returns_error(self):
        """Juego no encontrado en DB retorna error."""
        service, _ = make_sync_service()

        with patch.object(service.repo, "get_game_by_code", AsyncMock(return_value=None)):
            result = await service.sync_bans("mtg")

        assert "error" in result

    async def test_sync_fetch_exception_returns_error(self):
        """Excepción al hacer fetch HTTP retorna error."""
        service, _ = make_sync_service()
        game = make_game()

        with patch.object(service.repo, "get_game_by_code", AsyncMock(return_value=game)):
            with patch.object(
                service, "_fetch_scryfall_bans", AsyncMock(side_effect=Exception("Timeout"))
            ):
                result = await service.sync_bans("mtg")

        assert "error" in result
        assert "Timeout" in result["error"]

    async def test_sync_success_processes_all_formats(self):
        """Sync exitoso procesa múltiples formatos y devuelve stats."""
        service, _ = make_sync_service()
        game = make_game()

        bans_data = {
            "standard": [{"name": "Oko, Thief of Crowns"}],
            "modern": [],
        }
        expected_format_stats = {"added": 1, "removed": 0, "unchanged": 0, "errors": 0}

        with patch.object(service.repo, "get_game_by_code", AsyncMock(return_value=game)):
            with patch.object(
                service, "_fetch_scryfall_bans", AsyncMock(return_value=bans_data)
            ):
                with patch.object(
                    service,
                    "_sync_format_bans",
                    AsyncMock(return_value=expected_format_stats),
                ):
                    result = await service.sync_bans("mtg")

        assert "standard" in result
        assert "modern" in result


# === Tests de _fetch_scryfall_bans ===


class TestFetchScryfallBans:
    """Tests para el fetch HTTP a Scryfall."""

    async def test_fetch_success_parses_card_names(self):
        """Respuesta exitosa extrae nombres de cartas correctamente."""
        service, _ = make_sync_service()

        scryfall_response = {
            "data": [
                {"name": "Black Lotus", "object": "card"},
                {"name": "Ancestral Recall", "object": "card"},
            ]
        }

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=make_http_response(200, scryfall_response))

        with patch("rules_service.services.sync_service.httpx.AsyncClient", return_value=mock_client):
            result = await service._fetch_scryfall_bans()

        # Al menos un formato debe tener cartas
        all_cards = [card for cards in result.values() for card in cards]
        assert any(c["name"] in ("Black Lotus", "Ancestral Recall") for c in all_cards)

    async def test_fetch_404_format_returns_empty_list(self):
        """Un formato con 404 devuelve lista vacía (no hay bans)."""
        service, _ = make_sync_service()

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=make_http_response(404))

        with patch("rules_service.services.sync_service.httpx.AsyncClient", return_value=mock_client):
            result = await service._fetch_scryfall_bans()

        for _format_code, cards in result.items():
            assert cards == []

    async def test_fetch_http_error_returns_empty_list_for_format(self):
        """Error HTTP en un formato devuelve lista vacía en lugar de propagar."""
        service, _ = make_sync_service()

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=Exception("Network error"))

        with patch("rules_service.services.sync_service.httpx.AsyncClient", return_value=mock_client):
            result = await service._fetch_scryfall_bans()

        for _format_code, cards in result.items():
            assert isinstance(cards, list)


# === Tests de _sync_format_bans ===


class TestSyncFormatBans:
    """Tests para la sincronización de bans de un formato individual."""

    async def test_format_not_found_returns_skipped(self):
        """Formato no encontrado en DB retorna stats con skipped=True."""
        service, _ = make_sync_service()

        with patch.object(service.repo, "get_format_by_code", AsyncMock(return_value=None)):
            stats = await service._sync_format_bans("mtg", "unknown_format", [])

        assert stats.get("skipped") is True

    async def test_adds_new_bans(self):
        """Cartas nuevas en Scryfall se agregan a la DB."""
        service, _ = make_sync_service()
        fmt = make_format()

        # No hay bans actuales en DB
        with patch.object(service.repo, "get_format_by_code", AsyncMock(return_value=fmt)):
            with patch.object(service.repo, "get_banned_cards", AsyncMock(return_value=[])):
                stats = await service._sync_format_bans(
                    "mtg",
                    "standard",
                    [{"name": "Oko, Thief of Crowns"}],
                )

        assert stats["added"] == 1
        assert stats["removed"] == 0
        assert stats["unchanged"] == 0

    async def test_removes_stale_bans(self):
        """Cartas que ya no están en Scryfall se eliminan de la DB."""
        service, _ = make_sync_service()
        fmt = make_format()

        existing_ban = make_banned_card_obj("Old Banned Card")

        with patch.object(service.repo, "get_format_by_code", AsyncMock(return_value=fmt)):
            with patch.object(
                service.repo, "get_banned_cards", AsyncMock(return_value=[existing_ban])
            ):
                with patch.object(
                    service.repo, "is_card_banned", AsyncMock(return_value=existing_ban)
                ):
                    # Scryfall ya no tiene esa carta como baneada
                    stats = await service._sync_format_bans("mtg", "standard", [])

        assert stats["removed"] == 1
        assert stats["added"] == 0

    async def test_unchanged_bans_counted(self):
        """Cartas que siguen baneadas se cuentan como unchanged."""
        service, _ = make_sync_service()
        fmt = make_format()

        existing_ban = make_banned_card_obj("Deathrite Shaman")

        with patch.object(service.repo, "get_format_by_code", AsyncMock(return_value=fmt)):
            with patch.object(
                service.repo, "get_banned_cards", AsyncMock(return_value=[existing_ban])
            ):
                stats = await service._sync_format_bans(
                    "mtg",
                    "modern",
                    [{"name": "Deathrite Shaman"}],
                )

        assert stats["unchanged"] == 1
        assert stats["added"] == 0
        assert stats["removed"] == 0


# === Tests de _parse_date ===


class TestParseDate:
    """Tests para el parser de fechas."""

    def test_iso_format(self):
        service, _ = make_sync_service()
        result = service._parse_date("2024-06-24")
        assert result == date(2024, 6, 24)

    def test_slash_format_ymd(self):
        service, _ = make_sync_service()
        result = service._parse_date("2024/06/24")
        assert result == date(2024, 6, 24)

    def test_slash_format_mdy(self):
        service, _ = make_sync_service()
        result = service._parse_date("06/24/2024")
        assert result == date(2024, 6, 24)

    def test_dash_format_dmy(self):
        service, _ = make_sync_service()
        result = service._parse_date("24-06-2024")
        assert result == date(2024, 6, 24)

    def test_none_returns_none(self):
        service, _ = make_sync_service()
        result = service._parse_date(None)
        assert result is None

    def test_empty_string_returns_none(self):
        service, _ = make_sync_service()
        result = service._parse_date("")
        assert result is None

    def test_invalid_format_returns_none(self):
        service, _ = make_sync_service()
        result = service._parse_date("not-a-date")
        assert result is None
