"""Tests unitarios para seed_service.

Validan la estructura y completitud de los datos de seed sin requerir DB.
"""

import pytest

from rules_service.services.seed_service import (
    COMMANDER_CONSTRAINTS,
    GAMES,
    MTG_FORMATS,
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
