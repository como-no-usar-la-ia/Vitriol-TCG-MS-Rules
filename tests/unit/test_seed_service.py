"""Tests unitarios para seed_service.

Validan la estructura y completitud de los datos de seed sin requerir DB.
"""

import json
from pathlib import Path

import pytest

from rules_service.services.seed_service import (
    COMMANDER_CONSTRAINTS,
    GAMES,
    MTG_FORMATS,
    _LAIREN_BANNED_FORMATS,
    _load_lairen_formats,
)

MTG_FORMAT_CODES = {f["code"] for f in MTG_FORMATS}
EXPECTED_FORMAT_CODES = {"standard", "pioneer", "modern", "legacy", "vintage", "commander", "pauper"}


class TestGamesData:
    def test_games_contiene_mtg_y_lairen(self):
        codes = {g["code"] for g in GAMES}
        assert "mtg" in codes
        assert "lairen" in codes

    def test_games_tienen_campos___REDACTADO_AUTH__s(self):
        for game in GAMES:
            assert "code" in game
            assert "name" in game
            assert game["code"]  # no vacío
            assert game["name"]  # no vacío

    def test_games_codigos_en_minuscula(self):
        for game in GAMES:
            assert game["code"] == game["code"].lower()


class TestMTGFormats:
    def test_siete_formatos_mtg(self):
        assert len(MTG_FORMATS) == 7

    def test_contiene_todos_los_formatos_esperados(self):
        assert MTG_FORMAT_CODES == EXPECTED_FORMAT_CODES

    def test_cada_formato_tiene_campos___REDACTADO_AUTH__s(self):
        required = {"code", "name", "min_cards", "max_copies", "is_singleton"}
        for fmt in MTG_FORMATS:
            assert required.issubset(fmt.keys()), f"Faltan campos en {fmt['code']}"

    def test_constructed_tiene_60_cartas_minimo(self):
        constructed = [f for f in MTG_FORMATS if f["code"] != "commander"]
        for fmt in constructed:
            assert fmt["min_cards"] == 60, f"{fmt['code']} debe tener min_cards=60"

    def test_commander_es_singleton_100_cartas(self):
        commander = next(f for f in MTG_FORMATS if f["code"] == "commander")
        assert commander["is_singleton"] is True
        assert commander["min_cards"] == 100
        assert commander["max_cards"] == 100
        assert commander["max_copies"] == 1

    def test_formatos_no_singleton_tienen_max_copies_4(self):
        no_singleton = [f for f in MTG_FORMATS if not f["is_singleton"]]
        for fmt in no_singleton:
            assert fmt["max_copies"] == 4, f"{fmt['code']} debe tener max_copies=4"

    def test_codigos_en_minuscula(self):
        for fmt in MTG_FORMATS:
            assert fmt["code"] == fmt["code"].lower()

    def test_codigos_unicos(self):
        codes = [f["code"] for f in MTG_FORMATS]
        assert len(codes) == len(set(codes)), "Hay códigos de formato duplicados"

    def test_min_cards_positivo(self):
        for fmt in MTG_FORMATS:
            assert fmt["min_cards"] > 0

    def test_max_cards_none_o_positivo(self):
        for fmt in MTG_FORMATS:
            if fmt["max_cards"] is not None:
                assert fmt["max_cards"] > 0
                assert fmt["max_cards"] >= fmt["min_cards"]


class TestCommanderConstraints:
    def test_dos_constraints_para_commander(self):
        assert len(COMMANDER_CONSTRAINTS) == 2

    def test_contiene_color_identity(self):
        types = {c["constraint_type"] for c in COMMANDER_CONSTRAINTS}
        assert "color_identity" in types

    def test_contiene_commander_required(self):
        types = {c["constraint_type"] for c in COMMANDER_CONSTRAINTS}
        assert "commander_required" in types

    def test_cada_constraint_tiene_valor(self):
        for c in COMMANDER_CONSTRAINTS:
            assert "constraint_type" in c
            assert "constraint_value" in c
            assert isinstance(c["constraint_value"], dict)

    def test_color_identity_enabled(self):
        ci = next(c for c in COMMANDER_CONSTRAINTS if c["constraint_type"] == "color_identity")
        assert ci["constraint_value"].get("enabled") is True

    def test_commander_required_enabled(self):
        cr = next(c for c in COMMANDER_CONSTRAINTS if c["constraint_type"] == "commander_required")
        assert cr["constraint_value"].get("enabled") is True


class TestLairenFormats:
    @pytest.fixture(autouse=True)
    def _load_formats(self):
        self.formats = _load_lairen_formats()

    def test_ocho_formatos_lairen(self):
        assert len(self.formats) == 8

    def test_codigos_esperados(self):
        expected = {"dominacion", "antiguo", "guardian", "escudero", "alianza", "sellado", "draft", "alquimia"}
        codes = {f["code"] for f in self.formats}
        assert codes == expected

    def test_cada_formato_tiene_campos___REDACTADO_AUTH__s(self):
        required = {"code", "name", "min_cards", "max_copies", "is_singleton", "has_ban_list"}
        for fmt in self.formats:
            assert required.issubset(fmt.keys()), f"Faltan campos en {fmt['code']}"

    def test_codigos_en_minuscula(self):
        for fmt in self.formats:
            assert fmt["code"] == fmt["code"].lower()

    def test_codigos_unicos(self):
        codes = [f["code"] for f in self.formats]
        assert len(codes) == len(set(codes))

    def test_min_cards_positivo(self):
        for fmt in self.formats:
            assert fmt["min_cards"] > 0

    def test_max_cards_none_o_positivo(self):
        for fmt in self.formats:
            if fmt["max_cards"] is not None:
                assert fmt["max_cards"] > 0
                assert fmt["max_cards"] >= fmt["min_cards"]

    def test_guardian_es_singleton_60(self):
        guardian = next(f for f in self.formats if f["code"] == "guardian")
        assert guardian["is_singleton"] is True
        assert guardian["min_cards"] == 60
        assert guardian["max_cards"] == 60
        assert guardian["max_copies"] == 1

    def test_guardian_tiene_constraints(self):
        guardian = next(f for f in self.formats if f["code"] == "guardian")
        constraint_types = {c["constraint_type"] for c in guardian["constraints"]}
        assert "guardian_required" in constraint_types
        assert "single_tribe" in constraint_types

    def test_escudero_tiene_rarity_restriction(self):
        escudero = next(f for f in self.formats if f["code"] == "escudero")
        constraint_types = {c["constraint_type"] for c in escudero["constraints"]}
        assert "rarity_restriction" in constraint_types

    def test_formatos_con_ban_list(self):
        with_ban = [f["code"] for f in self.formats if f["has_ban_list"]]
        assert set(with_ban) == _LAIREN_BANNED_FORMATS

    def test_formatos_limitados_sin_ban(self):
        limited = [f for f in self.formats if f["code"] in {"sellado", "draft", "alquimia"}]
        for fmt in limited:
            assert fmt["has_ban_list"] is False

    def test_json_file_existe_y_es_valido(self):
        rules_dir = Path(__file__).parent.parent.parent
        path = rules_dir / "data" / "lairen_formats.json"
        assert path.exists(), "No existe data/lairen_formats.json"
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
        assert "formats" in data
        assert len(data["formats"]) == 8
