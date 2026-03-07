"""Tests para MTGRuleValidator."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from rules_service.api.schemas import DeckCard, DeckValidationRequest
from rules_service.services.validator import BASIC_LANDS, is_basic_land


# === Helpers ===


def make_game(code="mtg", name="Magic: The Gathering"):
    """Crear juego mock."""
    game = MagicMock()
    game.id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    game.code = code
    game.name = name
    game.active = True
    return game


def make_game_format(code="standard", name="Standard", is_active=True):
    """Crear mock de GameFormat (mtcg-common)."""
    gf = MagicMock()
    gf.id = uuid.UUID("00000000-0000-0000-0000-00000000000f")
    gf.code = code
    gf.name = name
    gf.is_active = is_active
    return gf


def make_format(code="standard", name="Standard", **kwargs):
    """Crear formato mock con atributos de game_format.

    Los atributos _gf_* simulan los datos que el repository agrega
    dinámicamente después del JOIN con game_format.
    """
    fmt = MagicMock()
    fmt.id = uuid.UUID("00000000-0000-0000-0000-000000000010")
    fmt.game_format_id = uuid.UUID("00000000-0000-0000-0000-00000000000f")
    # Atributos de game_format (poblados por JOIN en el repository)
    fmt._gf_code = code
    fmt._gf_name = name
    fmt._gf_is_active = True
    # Campos propios de rule_format
    fmt.min_cards = kwargs.get("min_cards", 60)
    fmt.max_cards = kwargs.get("max_cards", None)
    fmt.max_copies = kwargs.get("max_copies", 4)
    fmt.is_singleton = kwargs.get("is_singleton", False)
    return fmt


def make_card(name="Lightning Bolt", quantity=1, **kwargs):
    """Crear carta de mazo."""
    return DeckCard(
        canonical_name=name,
        quantity=quantity,
        is_commander=kwargs.get("is_commander", False),
        is_sideboard=kwargs.get("is_sideboard", False),
        color_identity=kwargs.get("color_identity", []),
        type_line=kwargs.get("type_line"),
    )


# === Tests de helper functions ===


class TestBasicLands:
    """Tests para is_basic_land."""

    def test_basic_land_plains(self):
        assert is_basic_land("Plains") is True

    def test_basic_land_island(self):
        assert is_basic_land("Island") is True

    def test_basic_land_snow_covered(self):
        assert is_basic_land("Snow-Covered Mountain") is True

    def test_basic_land_wastes(self):
        assert is_basic_land("Wastes") is True

    def test_non_basic_land(self):
        assert is_basic_land("Lightning Bolt") is False

    def test_dual_land_not_basic(self):
        assert is_basic_land("Steam Vents") is False

    def test_basic_lands_count(self):
        assert len(BASIC_LANDS) == 11


# === Tests de deck size ===


class TestDeckSize:
    """Tests para validación de tamaño de mazo."""

    @pytest.mark.asyncio
    async def test_deck_too_small(self):
        """Mazo con menos cartas que el mínimo."""
        game = make_game()
        fmt = make_format( min_cards=60)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            request = DeckValidationRequest(
                format_code="standard",
                cards=[make_card("Lightning Bolt", 4), make_card("Mountain", 20)],
            )
            result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "DECK_TOO_SMALL" for e in result.errors)
        assert result.stats.main_deck_cards == 24

    @pytest.mark.asyncio
    async def test_deck_too_large_commander(self):
        """Mazo Commander con más de 99 cartas."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            # 101 cartas en main deck
            cards = [make_card(f"Card {i}", 1) for i in range(101)]
            cards[0].is_commander = True
            cards[0].color_identity = ["R"]
            cards[0].type_line = "Legendary Creature — Human Wizard"

            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "DECK_TOO_LARGE" for e in result.errors)

    @pytest.mark.asyncio
    async def test_deck_exact_size(self):
        """Mazo con exactamente el mínimo de cartas."""
        game = make_game()
        fmt = make_format( min_cards=60)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Lightning Bolt", 4),
                make_card("Mountain", 56),
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        assert not any(e.code == "DECK_TOO_SMALL" for e in result.errors)
        assert not any(e.code == "DECK_TOO_LARGE" for e in result.errors)


# === Tests de cartas baneadas ===


class TestBannedCards:
    """Tests para cartas prohibidas."""

    @pytest.mark.asyncio
    async def test_banned_card_error(self):
        """Carta baneada genera error."""
        game = make_game()
        fmt = make_format()

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value={"Deathrite Shaman"})
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Deathrite Shaman", 1),
                make_card("Forest", 59),
            ]
            request = DeckValidationRequest(format_code="modern", cards=cards)
            result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "BANNED_CARD" and "Deathrite Shaman" in e.message for e in result.errors)

    @pytest.mark.asyncio
    async def test_multiple_banned_cards(self):
        """Múltiples cartas baneadas generan múltiples errores."""
        game = make_game()
        fmt = make_format()

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value={
                "Deathrite Shaman", "Mental Misstep", "Treasure Cruise"
            })
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Deathrite Shaman", 1),
                make_card("Mental Misstep", 1),
                make_card("Island", 58),
            ]
            request = DeckValidationRequest(format_code="modern", cards=cards)
            result = await validator.validate("mtg", request)

        banned_errors = [e for e in result.errors if e.code == "BANNED_CARD"]
        assert len(banned_errors) == 2


# === Tests de límite de copias ===


class TestCardCopies:
    """Tests para límites de copias."""

    @pytest.mark.asyncio
    async def test_too_many_copies(self):
        """Más de 4 copias de una carta genera error."""
        game = make_game()
        fmt = make_format( max_copies=4)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Lightning Bolt", 5),  # Too many
                make_card("Mountain", 55),
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "TOO_MANY_COPIES" for e in result.errors)

    @pytest.mark.asyncio
    async def test_basic_land_exempt(self):
        """Tierras básicas exentas del límite de copias."""
        game = make_game()
        fmt = make_format( max_copies=4)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Mountain", 20),  # Basic land, exempt from 4-copy limit
                make_card("Lightning Bolt", 4),
                make_card("Shock", 4),
                make_card("Mountain", 32),  # More basic lands
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        # No error for 52 Mountains total (basic lands exempt)
        assert not any(e.code == "TOO_MANY_COPIES" for e in result.errors)

    @pytest.mark.asyncio
    async def test_card_limit_override(self):
        """Límite especial de carta (Seven Dwarves = 7)."""
        game = make_game()
        fmt = make_format( max_copies=4)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={"Seven Dwarves": 7})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Seven Dwarves", 7),  # Special limit
                make_card("Mountain", 53),
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        # 7 copies allowed for Seven Dwarves
        assert not any(e.code == "CARD_LIMIT_EXCEEDED" for e in result.errors)


# === Tests de singleton (Commander) ===


class TestSingleton:
    """Tests para formato singleton."""

    @pytest.mark.asyncio
    async def test_singleton_violation(self):
        """Más de 1 copia en formato singleton genera error."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True, max_copies=1)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
                make_card("Sol Ring", 2),  # Violation!
                make_card("Mountain", 97),
            ]
            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        singleton_errors = [e for e in result.errors if e.code == "SINGLETON_VIOLATION"]
        assert len(singleton_errors) == 1  # exactamente 1, no 2 (bug de doble error corregido)

    @pytest.mark.asyncio
    async def test_singleton_basic_land_exempt(self):
        """Tierras básicas exentas de singleton."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True, max_copies=1)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
                make_card("Mountain", 99),  # OK for singleton
            ]
            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        # No singleton violation for basic lands
        singleton_errors = [e for e in result.errors if e.code == "SINGLETON_VIOLATION"]
        assert len(singleton_errors) == 0


# === Tests de color identity ===


class TestColorIdentity:
    """Tests para identidad de color en Commander."""

    @pytest.mark.asyncio
    async def test_color_identity_ok(self):
        """Carta dentro de identidad del commander."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            # Commander R U
            # Lightning Bolt R - OK
            # Counterspell U U - OK
            cards = [
                make_card("Commander", 1, is_commander=True, color_identity=["R", "U"], type_line="Legendary Creature"),
                make_card("Lightning Bolt", 1, color_identity=["R"]),
                make_card("Counterspell", 1, color_identity=["U", "U"]),
                make_card("Mountain", 97, color_identity=[]),
            ]
            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        assert not any(e.code == "COLOR_IDENTITY_VIOLATION" for e in result.errors)

    @pytest.mark.asyncio
    async def test_color_identity_violation(self):
        """Carta fuera de identidad del commander."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            # Commander R only
            # Counterspell U U - VIOLATION (U not in commander identity)
            cards = [
                make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
                make_card("Counterspell", 1, color_identity=["U"]),
                make_card("Mountain", 98, color_identity=[]),
            ]
            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        assert any(e.code == "COLOR_IDENTITY_VIOLATION" for e in result.errors)

    @pytest.mark.asyncio
    async def test_color_identity_colorless_allowed(self):
        """Cartas incoloras permitidas con cualquier commander."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            # Commander R only
            # Artifact (colorless) - OK
            cards = [
                make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
                make_card("Sol Ring", 1, color_identity=[]),  # Colorless
                make_card("Mountain", 98, color_identity=[]),
            ]
            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        assert not any(e.code == "COLOR_IDENTITY_VIOLATION" for e in result.errors)


# === Tests de commander ===


class TestCommander:
    """Tests para requisitos de commander."""

    @pytest.mark.asyncio
    async def test_missing_commander(self):
        """Falta commander en formato que lo requiere."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [make_card(f"Card {i}", 1) for i in range(100)]
            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        assert any(e.code == "MISSING_COMMANDER" for e in result.errors)

    @pytest.mark.asyncio
    async def test_invalid_commander_not_legendary_creature(self):
        """Commander no es criatura legendaria."""
        game = make_game()
        fmt = make_format( code="commander", min_cards=100, max_cards=100, is_singleton=True)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={
                "color_identity": {"enabled": True},
                "commander_required": {"enabled": True},
            })

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            # Commander is a sorcery, not a creature
            cards = [
                make_card("Lightning Bolt", 1, is_commander=True, color_identity=["R"], type_line="Instant"),
                make_card("Mountain", 99, color_identity=[]),
            ]
            request = DeckValidationRequest(format_code="commander", cards=cards)
            result = await validator.validate("mtg", request)

        assert any(e.code == "INVALID_COMMANDER" for e in result.errors)


# === Tests de integración ===


class TestValidDeck:
    """Tests para mazos válidos completos."""

    @pytest.mark.asyncio
    async def test_valid_standard_deck(self):
        """Mazo Standard válido."""
        game = make_game()
        fmt = make_format( min_cards=60, max_copies=4)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Lightning Bolt", 4),
                make_card("Shock", 4),
                make_card("Mountain", 52),
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        assert result.valid is True
        assert len(result.errors) == 0
        assert result.stats.total_cards == 60
        assert result.stats.unique_cards == 3

    @pytest.mark.asyncio
    async def test_game_not_found(self):
        """Juego no encontrado."""
        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=None)

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            request = DeckValidationRequest(format_code="standard", cards=[make_card()])
            result = await validator.validate("unknown", request)

        assert result.valid is False
        assert any(e.code == "GAME_NOT_FOUND" for e in result.errors)

    @pytest.mark.asyncio
    async def test_format_not_found(self):
        """Formato no encontrado."""
        game = make_game()

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=None)

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            request = DeckValidationRequest(format_code="unknown", cards=[make_card()])
            result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "FORMAT_NOT_FOUND" for e in result.errors)

    @pytest.mark.asyncio
    async def test_multiple_errors(self):
        """Mazo con múltiples errores."""
        game = make_game()
        fmt = make_format( min_cards=60, max_copies=4)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value={"Deathrite Shaman"})
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Deathrite Shaman", 1),  # Banned
                make_card("Lightning Bolt", 5),    # Too many copies
                make_card("Mountain", 30),         # Deck too small
            ]
            request = DeckValidationRequest(format_code="modern", cards=cards)
            result = await validator.validate("mtg", request)

        assert result.valid is False
        error_codes = {e.code for e in result.errors}
        assert "BANNED_CARD" in error_codes
        assert "TOO_MANY_COPIES" in error_codes
        assert "DECK_TOO_SMALL" in error_codes


# === Tests de sideboard ===


class TestSideboard:
    """Tests para sideboard."""

    @pytest.mark.asyncio
    async def test_sideboard_not_counted_in_main(self):
        """Sideboard no cuenta para tamaño del mazo principal."""
        game = make_game()
        fmt = make_format( min_cards=60)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Lightning Bolt", 4),
                make_card("Mountain", 56),
                make_card("Shatter", 4, is_sideboard=True),  # Sideboard
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        assert result.stats.main_deck_cards == 60
        assert result.stats.sideboard_cards == 4
        assert result.stats.total_cards == 64

    @pytest.mark.asyncio
    async def test_sideboard_too_large(self):
        """Sideboard con más de 15 cartas genera error."""
        game = make_game()
        fmt = make_format(min_cards=60)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Lightning Bolt", 4),
                make_card("Mountain", 56),
                make_card("Shatter", 16, is_sideboard=True),  # 16 > 15
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        assert any(e.code == "SIDEBOARD_TOO_LARGE" for e in result.errors)

    @pytest.mark.asyncio
    async def test_sideboard_exact_limit_ok(self):
        """Sideboard con exactamente 15 cartas es válido."""
        game = make_game()
        fmt = make_format(min_cards=60)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value=set())
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Lightning Bolt", 4),
                make_card("Mountain", 56),
                make_card("Shatter", 15, is_sideboard=True),  # exactamente 15
            ]
            request = DeckValidationRequest(format_code="standard", cards=cards)
            result = await validator.validate("mtg", request)

        assert not any(e.code == "SIDEBOARD_TOO_LARGE" for e in result.errors)

    @pytest.mark.asyncio
    async def test_restricted_card_split_main_sideboard(self):
        """1 copia en main + 1 en sideboard de carta restringida debe fallar."""
        game = make_game()
        fmt = make_format(min_cards=60)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value={"Black Lotus"})
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Black Lotus", 1),                          # main
                make_card("Black Lotus", 1, is_sideboard=True),       # sideboard
                make_card("Mountain", 58),
            ]
            request = DeckValidationRequest(format_code="vintage", cards=cards)
            result = await validator.validate("mtg", request)

        assert any(e.code == "RESTRICTED_CARD" for e in result.errors)

    @pytest.mark.asyncio
    async def test_restricted_card_one_copy_ok(self):
        """1 copia de carta restringida solo en main debe pasar."""
        game = make_game()
        fmt = make_format(min_cards=60)

        mock_session = AsyncMock()

        with patch("rules_service.services.validator.RulesRepository") as MockRepo:
            repo = MockRepo.return_value
            repo.get_game_by_code = AsyncMock(return_value=game)
            repo.get_format_by_code = AsyncMock(return_value=fmt)
            repo.get_banned_card_names = AsyncMock(return_value=set())
            repo.get_restricted_card_names = AsyncMock(return_value={"Black Lotus"})
            repo.get_card_limits_dict = AsyncMock(return_value={})
            repo.get_format_constraints_dict = AsyncMock(return_value={})

            from rules_service.services.validator import MTGRuleValidator
            validator = MTGRuleValidator(mock_session)

            cards = [
                make_card("Black Lotus", 1),  # 1 copia solo en main
                make_card("Mountain", 59),
            ]
            request = DeckValidationRequest(format_code="vintage", cards=cards)
            result = await validator.validate("mtg", request)

        assert not any(e.code == "RESTRICTED_CARD" for e in result.errors)
