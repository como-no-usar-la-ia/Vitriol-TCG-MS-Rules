"""Tests para MTGRuleValidator."""

from unittest.mock import AsyncMock, patch

import pytest

from rules_service.api.schemas import DeckCard, DeckValidationRequest
from rules_service.services.validator import BASIC_LANDS, MTGRuleValidator, is_basic_land
from tests.conftest import make_format, make_game

# === Helpers ===


def make_card(name="Lightning Bolt", quantity=1, **kwargs):
    """Crear carta de mazo."""
    return DeckCard(
        canonical_name=name,
        quantity=quantity,
        is_commander=kwargs.get("is_commander", False),
        is_sideboard=kwargs.get("is_sideboard", False),
        color_identity=kwargs.get("color_identity", []),
        type_line=kwargs.get("type_line"),
        rarity=kwargs.get("rarity"),
        subtypes=kwargs.get("subtypes", []),
        supertype=kwargs.get("supertype"),
    )


def commander_format(**kwargs):
    """Formato Commander con defaults para tests de singleton/color identity."""
    return make_format(
        code="commander",
        name="Commander",
        min_cards=100,
        max_cards=100,
        is_singleton=True,
        max_copies=1,
        **kwargs,
    )


COMMANDER_CONSTRAINTS = {
    "color_identity": {"enabled": True},
    "commander_required": {"enabled": True},
}


# === Fixtures ===


@pytest.fixture
def mock_repo():
    """Mock de RulesRepository con defaults para mazo Standard válido.

    Cada test puede override individual atributos:
        mock_repo.get_banned_card_names.return_value = {"Carta Baneada"}
        mock_repo.get_format_by_code.return_value = commander_format()
    """
    with patch("rules_service.services.validator.RulesRepository") as mock_repo_cls:
        repo = mock_repo_cls.return_value
        repo.get_game_by_code = AsyncMock(return_value=make_game())
        repo.get_format_by_code = AsyncMock(return_value=make_format())
        repo.get_banned_card_names = AsyncMock(return_value=set())
        repo.get_restricted_card_names = AsyncMock(return_value=set())
        repo.get_card_limits_dict = AsyncMock(return_value={})
        repo.get_format_constraints_dict = AsyncMock(return_value={})
        yield repo


@pytest.fixture
def validator(mock_repo):
    """MTGRuleValidator listo para usar con repo mockeado."""
    return MTGRuleValidator(AsyncMock())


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

    async def test_deck_too_small(self, mock_repo, validator):
        """Mazo con menos cartas que el mínimo."""
        request = DeckValidationRequest(
            format_code="standard",
            cards=[make_card("Lightning Bolt", 4), make_card("Mountain", 20)],
        )
        result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "DECK_TOO_SMALL" for e in result.errors)
        assert result.stats.main_deck_cards == 24

    async def test_deck_too_large_commander(self, mock_repo, validator):
        """Mazo Commander con más de 99 cartas."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

        cards = [make_card(f"Card {i}", 1) for i in range(101)]
        cards[0].is_commander = True
        cards[0].color_identity = ["R"]
        cards[0].type_line = "Legendary Creature — Human Wizard"

        request = DeckValidationRequest(format_code="commander", cards=cards)
        result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "DECK_TOO_LARGE" for e in result.errors)

    async def test_deck_exact_size(self, mock_repo, validator):
        """Mazo con exactamente el mínimo de cartas es válido."""
        cards = [make_card("Lightning Bolt", 4), make_card("Mountain", 56)]
        request = DeckValidationRequest(format_code="standard", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "DECK_TOO_SMALL" for e in result.errors)
        assert not any(e.code == "DECK_TOO_LARGE" for e in result.errors)


# === Tests de cartas baneadas ===


class TestBannedCards:
    """Tests para cartas prohibidas."""

    async def test_banned_card_error(self, mock_repo, validator):
        """Carta baneada genera error."""
        mock_repo.get_banned_card_names.return_value = {"Deathrite Shaman"}

        cards = [make_card("Deathrite Shaman", 1), make_card("Forest", 59)]
        request = DeckValidationRequest(format_code="modern", cards=cards)
        result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "BANNED_CARD" and "Deathrite Shaman" in e.message for e in result.errors)

    async def test_multiple_banned_cards(self, mock_repo, validator):
        """Múltiples cartas baneadas generan múltiples errores."""
        mock_repo.get_banned_card_names.return_value = {
            "Deathrite Shaman", "Mental Misstep", "Treasure Cruise"
        }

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

    async def test_too_many_copies(self, mock_repo, validator):
        """Más de 4 copias de una carta genera error."""
        cards = [make_card("Lightning Bolt", 5), make_card("Mountain", 55)]
        request = DeckValidationRequest(format_code="standard", cards=cards)
        result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "TOO_MANY_COPIES" for e in result.errors)

    async def test_basic_land_exempt(self, mock_repo, validator):
        """Tierras básicas exentas del límite de copias."""
        cards = [
            make_card("Mountain", 20),
            make_card("Lightning Bolt", 4),
            make_card("Shock", 4),
            make_card("Mountain", 32),  # Total 52 Mountains — OK por ser tierra básica
        ]
        request = DeckValidationRequest(format_code="standard", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "TOO_MANY_COPIES" for e in result.errors)

    async def test_card_limit_override(self, mock_repo, validator):
        """Límite especial de carta (Seven Dwarves = 7)."""
        mock_repo.get_card_limits_dict.return_value = {"Seven Dwarves": 7}

        cards = [make_card("Seven Dwarves", 7), make_card("Mountain", 53)]
        request = DeckValidationRequest(format_code="standard", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "CARD_LIMIT_EXCEEDED" for e in result.errors)


# === Tests de singleton (Commander) ===


class TestSingleton:
    """Tests para formato singleton."""

    async def test_singleton_violation(self, mock_repo, validator):
        """Más de 1 copia en formato singleton genera error."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

        cards = [
            make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
            make_card("Sol Ring", 2),  # Violación
            make_card("Mountain", 97),
        ]
        request = DeckValidationRequest(format_code="commander", cards=cards)
        result = await validator.validate("mtg", request)

        singleton_errors = [e for e in result.errors if e.code == "SINGLETON_VIOLATION"]
        assert len(singleton_errors) == 1

    async def test_singleton_basic_land_exempt(self, mock_repo, validator):
        """Tierras básicas exentas de singleton."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

        cards = [
            make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
            make_card("Mountain", 99),  # OK en singleton
        ]
        request = DeckValidationRequest(format_code="commander", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "SINGLETON_VIOLATION" for e in result.errors)


# === Tests de color identity ===


class TestColorIdentity:
    """Tests para identidad de color en Commander."""

    async def test_color_identity_ok(self, mock_repo, validator):
        """Carta dentro de identidad del commander."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

        cards = [
            make_card("Commander", 1, is_commander=True, color_identity=["R", "U"], type_line="Legendary Creature"),
            make_card("Lightning Bolt", 1, color_identity=["R"]),
            make_card("Counterspell", 1, color_identity=["U", "U"]),
            make_card("Mountain", 97, color_identity=[]),
        ]
        request = DeckValidationRequest(format_code="commander", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "COLOR_IDENTITY_VIOLATION" for e in result.errors)

    async def test_color_identity_violation(self, mock_repo, validator):
        """Carta fuera de identidad del commander genera error."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

        cards = [
            make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
            make_card("Counterspell", 1, color_identity=["U"]),  # U no está en R
            make_card("Mountain", 98, color_identity=[]),
        ]
        request = DeckValidationRequest(format_code="commander", cards=cards)
        result = await validator.validate("mtg", request)

        assert any(e.code == "COLOR_IDENTITY_VIOLATION" for e in result.errors)

    async def test_color_identity_colorless_allowed(self, mock_repo, validator):
        """Cartas incoloras permitidas con cualquier commander."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

        cards = [
            make_card("Commander", 1, is_commander=True, color_identity=["R"], type_line="Legendary Creature"),
            make_card("Sol Ring", 1, color_identity=[]),  # Incoloro — OK
            make_card("Mountain", 98, color_identity=[]),
        ]
        request = DeckValidationRequest(format_code="commander", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "COLOR_IDENTITY_VIOLATION" for e in result.errors)


# === Tests de commander ===


class TestCommander:
    """Tests para requisitos de commander."""

    async def test_missing_commander(self, mock_repo, validator):
        """Falta commander en formato que lo requiere."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

        cards = [make_card(f"Card {i}", 1) for i in range(100)]
        request = DeckValidationRequest(format_code="commander", cards=cards)
        result = await validator.validate("mtg", request)

        assert any(e.code == "MISSING_COMMANDER" for e in result.errors)

    async def test_invalid_commander_not_legendary_creature(self, mock_repo, validator):
        """Commander que no es criatura legendaria genera error."""
        mock_repo.get_format_by_code.return_value = commander_format()
        mock_repo.get_format_constraints_dict.return_value = COMMANDER_CONSTRAINTS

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

    async def test_valid_standard_deck(self, mock_repo, validator):
        """Mazo Standard válido."""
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

    async def test_game_not_found(self, mock_repo, validator):
        """Juego no encontrado."""
        mock_repo.get_game_by_code.return_value = None

        request = DeckValidationRequest(format_code="standard", cards=[make_card()])
        result = await validator.validate("unknown", request)

        assert result.valid is False
        assert any(e.code == "GAME_NOT_FOUND" for e in result.errors)

    async def test_format_not_found(self, mock_repo, validator):
        """Formato no encontrado."""
        mock_repo.get_format_by_code.return_value = None

        request = DeckValidationRequest(format_code="unknown", cards=[make_card()])
        result = await validator.validate("mtg", request)

        assert result.valid is False
        assert any(e.code == "FORMAT_NOT_FOUND" for e in result.errors)

    async def test_multiple_errors(self, mock_repo, validator):
        """Mazo con múltiples errores simultáneos."""
        mock_repo.get_banned_card_names.return_value = {"Deathrite Shaman"}

        cards = [
            make_card("Deathrite Shaman", 1),  # Baneada
            make_card("Lightning Bolt", 5),    # Demasiadas copias
            make_card("Mountain", 30),         # Mazo muy chico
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

    async def test_sideboard_not_counted_in_main(self, mock_repo, validator):
        """Sideboard no cuenta para tamaño del mazo principal."""
        cards = [
            make_card("Lightning Bolt", 4),
            make_card("Mountain", 56),
            make_card("Shatter", 4, is_sideboard=True),
        ]
        request = DeckValidationRequest(format_code="standard", cards=cards)
        result = await validator.validate("mtg", request)

        assert result.stats.main_deck_cards == 60
        assert result.stats.sideboard_cards == 4
        assert result.stats.total_cards == 64

    async def test_sideboard_too_large(self, mock_repo, validator):
        """Sideboard con más de 15 cartas genera error."""
        cards = [
            make_card("Lightning Bolt", 4),
            make_card("Mountain", 56),
            make_card("Shatter", 16, is_sideboard=True),  # 16 > 15
        ]
        request = DeckValidationRequest(format_code="standard", cards=cards)
        result = await validator.validate("mtg", request)

        assert any(e.code == "SIDEBOARD_TOO_LARGE" for e in result.errors)

    async def test_sideboard_exact_limit_ok(self, mock_repo, validator):
        """Sideboard con exactamente 15 cartas es válido."""
        cards = [
            make_card("Lightning Bolt", 4),
            make_card("Mountain", 56),
            make_card("Shatter", 15, is_sideboard=True),
        ]
        request = DeckValidationRequest(format_code="standard", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "SIDEBOARD_TOO_LARGE" for e in result.errors)

    async def test_restricted_card_split_main_sideboard(self, mock_repo, validator):
        """1 copia en main + 1 en sideboard de carta restringida genera error."""
        mock_repo.get_restricted_card_names.return_value = {"Black Lotus"}

        cards = [
            make_card("Black Lotus", 1),
            make_card("Black Lotus", 1, is_sideboard=True),
            make_card("Mountain", 58),
        ]
        request = DeckValidationRequest(format_code="vintage", cards=cards)
        result = await validator.validate("mtg", request)

        assert any(e.code == "RESTRICTED_CARD" for e in result.errors)

    async def test_restricted_card_one_copy_ok(self, mock_repo, validator):
        """1 copia de carta restringida solo en main es válido."""
        mock_repo.get_restricted_card_names.return_value = {"Black Lotus"}

        cards = [
            make_card("Black Lotus", 1),
            make_card("Mountain", 59),
        ]
        request = DeckValidationRequest(format_code="vintage", cards=cards)
        result = await validator.validate("mtg", request)

        assert not any(e.code == "RESTRICTED_CARD" for e in result.errors)


# === Constraints de Lairen ===

# Tests directos de los métodos de validación (sin mocks de repository,
# ya que son funciones puras que operan sobre listas de DeckCard).


GUARDIAN_CONSTRAINTS = {
    "guardian_required": {"enabled": True, "supertype": "Realeza"},
    "single_tribe": {"enabled": True},
}

ESCUDERO_CONSTRAINTS = {
    "rarity_restriction": {"enabled": True, "allowed_rarities": ["common", "uncommon"]},
}

ALIANZA_CONSTRAINTS = {
    "single_tribe": {"enabled": True},
}


class TestGuardianRequired:
    """Tests para constraint guardian_required."""

    def test_guardian_ok(self):
        """Mazo con exactamente 1 Realeza pasa validación."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Rey Augustus", 1, supertype="REALEZA", subtypes=["SOLDADO", "REALEZA"]),
            make_card("Soldado", 1, subtypes=["SOLDADO"]),
        ]
        constraints = {"guardian_required": {"enabled": True, "supertype": "Realeza"}}
        errors, guardian = v._validate_guardian_required(cards, constraints)
        assert len(errors) == 0
        assert guardian is not None
        assert guardian.canonical_name == "Rey Augustus"

    def test_missing_guardian(self):
        """Sin carta Realeza genera error MISSING_GUARDIAN."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Soldado", 1, subtypes=["SOLDADO"]),
            make_card("Dragon", 1, subtypes=["DRAGON"]),
        ]
        constraints = {"guardian_required": {"enabled": True, "supertype": "Realeza"}}
        errors, guardian = v._validate_guardian_required(cards, constraints)
        assert len(errors) == 1
        assert errors[0].code == "MISSING_GUARDIAN"
        assert guardian is None

    def test_multiple_guardians(self):
        """Más de 1 carta Realeza genera error MULTIPLE_GUARDIANS."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Rey Augustus", 1, supertype="REALEZA", subtypes=["SOLDADO"]),
            make_card("Reina Sofia", 1, supertype="REALEZA", subtypes=["NOBLE"]),
        ]
        constraints = {"guardian_required": {"enabled": True, "supertype": "Realeza"}}
        errors, guardian = v._validate_guardian_required(cards, constraints)
        assert len(errors) == 1
        assert errors[0].code == "MULTIPLE_GUARDIANS"
        assert guardian is None

    def test_guardian_case_insensitive(self):
        """Match de supertype es case-insensitive."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Rey", 1, supertype="realeza"),
        ]
        constraints = {"guardian_required": {"enabled": True, "supertype": "REALEZA"}}
        errors, guardian = v._validate_guardian_required(cards, constraints)
        assert len(errors) == 0
        assert guardian is not None


class TestSingleTribe:
    """Tests para constraint single_tribe."""

    def test_tribe_ok_guardian_format(self):
        """Cartas comparten tribu del guardián."""
        v = MTGRuleValidator(AsyncMock())
        guardian = make_card("Rey", 1, supertype="REALEZA", subtypes=["SOLDADO", "REALEZA"])
        cards = [
            guardian,
            make_card("Soldado A", 1, subtypes=["SOLDADO"]),
            make_card("Soldado B", 1, subtypes=["SOLDADO", "GUERRERO"]),
        ]
        constraints = {
            "guardian_required": {"enabled": True, "supertype": "Realeza"},
            "single_tribe": {"enabled": True},
        }
        errors = v._validate_single_tribe(cards, constraints, guardian=guardian)
        assert len(errors) == 0

    def test_tribe_mismatch_guardian_format(self):
        """Carta con tribu distinta al guardián genera error."""
        v = MTGRuleValidator(AsyncMock())
        guardian = make_card("Rey", 1, supertype="REALEZA", subtypes=["SOLDADO", "REALEZA"])
        cards = [
            guardian,
            make_card("Dragon", 1, subtypes=["DRAGON"]),
        ]
        constraints = {
            "guardian_required": {"enabled": True, "supertype": "Realeza"},
            "single_tribe": {"enabled": True},
        }
        errors = v._validate_single_tribe(cards, constraints, guardian=guardian)
        assert len(errors) == 1
        assert errors[0].code == "TRIBE_MISMATCH"

    def test_no_subtypes_card_allowed(self):
        """Carta sin subtypes siempre permitida (no restringida por tribu)."""
        v = MTGRuleValidator(AsyncMock())
        guardian = make_card("Rey", 1, supertype="REALEZA", subtypes=["SOLDADO", "REALEZA"])
        cards = [
            guardian,
            make_card("Hechizo", 1),  # sin subtypes
        ]
        constraints = {
            "guardian_required": {"enabled": True, "supertype": "Realeza"},
            "single_tribe": {"enabled": True},
        }
        errors = v._validate_single_tribe(cards, constraints, guardian=guardian)
        assert len(errors) == 0

    def test_supertype_excluded_from_tribe(self):
        """El supertype (REALEZA) se excluye de los subtypes de referencia del guardián."""
        v = MTGRuleValidator(AsyncMock())
        # Guardián solo tiene REALEZA como subtype → referencia queda vacía
        guardian = make_card("Rey", 1, supertype="REALEZA", subtypes=["REALEZA"])
        cards = [
            guardian,
            make_card("Otra", 1, subtypes=["REALEZA"]),  # Comparte REALEZA como subtype
        ]
        constraints = {
            "guardian_required": {"enabled": True, "supertype": "Realeza"},
            "single_tribe": {"enabled": True},
        }
        # Referencia vacía → toda carta con subtypes falla
        errors = v._validate_single_tribe(cards, constraints, guardian=guardian)
        assert len(errors) == 1
        assert errors[0].code == "TRIBE_MISMATCH"

    def test_alianza_common_tribe(self):
        """Alianza: todas las cartas comparten al menos una tribu."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("A", 1, subtypes=["SOLDADO", "GUERRERO"]),
            make_card("B", 1, subtypes=["SOLDADO", "NOBLE"]),
            make_card("C", 1, subtypes=["SOLDADO"]),
        ]
        constraints = ALIANZA_CONSTRAINTS
        errors = v._validate_single_tribe(cards, constraints, guardian=None)
        assert len(errors) == 0

    def test_alianza_no_common_tribe(self):
        """Alianza: cartas sin tribu en común generan error."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("A", 1, subtypes=["SOLDADO"]),
            make_card("B", 1, subtypes=["DRAGON"]),
        ]
        constraints = ALIANZA_CONSTRAINTS
        errors = v._validate_single_tribe(cards, constraints, guardian=None)
        assert len(errors) == 2
        assert all(e.code == "TRIBE_MISMATCH" for e in errors)

    def test_alianza_all_empty_subtypes(self):
        """Alianza: sin subtypes no aplica restricción."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("A", 1),
            make_card("B", 1),
        ]
        constraints = ALIANZA_CONSTRAINTS
        errors = v._validate_single_tribe(cards, constraints, guardian=None)
        assert len(errors) == 0


class TestRarityRestriction:
    """Tests para constraint rarity_restriction."""

    def test_all_allowed_rarities(self):
        """Todas las cartas con rareza permitida."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Soldado", 1, rarity="common"),
            make_card("Capitan", 1, rarity="uncommon"),
        ]
        errors = v._validate_rarity_restriction(cards, ESCUDERO_CONSTRAINTS)
        assert len(errors) == 0

    def test_rare_not_allowed(self):
        """Carta rare en formato que solo permite common/uncommon."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Soldado", 1, rarity="common"),
            make_card("Heroe", 1, rarity="rare"),
        ]
        errors = v._validate_rarity_restriction(cards, ESCUDERO_CONSTRAINTS)
        assert len(errors) == 1
        assert errors[0].code == "RARITY_NOT_ALLOWED"
        assert "Heroe" in errors[0].message

    def test_card_without_rarity_allowed(self):
        """Carta sin rarity (backward compat) no genera error."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Soldado", 1, rarity="common"),
            make_card("SinRareza", 1),  # rarity=None
        ]
        errors = v._validate_rarity_restriction(cards, ESCUDERO_CONSTRAINTS)
        assert len(errors) == 0

    def test_case_insensitive(self):
        """Comparación de rareza es case-insensitive."""
        v = MTGRuleValidator(AsyncMock())
        cards = [
            make_card("Soldado", 1, rarity="Common"),
            make_card("Capitan", 1, rarity="Uncommon"),
        ]
        errors = v._validate_rarity_restriction(cards, ESCUDERO_CONSTRAINTS)
        assert len(errors) == 0
