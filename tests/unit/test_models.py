"""Tests para modelos SQLAlchemy del Rule Engine Service."""

import uuid

from rules_service.db.models import (
    RuleBannedCard,
    RuleCardLimit,
    RuleFormat,
    RuleFormatConstraint,
    RuleGame,
)


class TestRuleGameModel:
    """Tests para el modelo RuleGame."""

    def test_tablename(self):
        assert RuleGame.__tablename__ == "rule_game"

    def test_columns_exist(self):
        columns = {c.name for c in RuleGame.__table__.columns}
        assert "id" in columns
        assert "code" in columns
        assert "name" in columns
        assert "active" in columns

    def test_code_is_unique(self):
        code_col = RuleGame.__table__.columns["code"]
        assert code_col.unique is True

    def test_code_not_nullable(self):
        code_col = RuleGame.__table__.columns["code"]
        assert code_col.nullable is False


class TestRuleFormatModel:
    """Tests para el modelo RuleFormat."""

    def test_tablename(self):
        assert RuleFormat.__tablename__ == "rule_format"

    def test_columns_exist(self):
        """Verifica que las columnas correctas existen.

        Nota: code, name, is_active están en game_format via FK.
        rule_format solo tiene campos específicos de validación.
        """
        columns = {c.name for c in RuleFormat.__table__.columns}
        expected = {
            "id", "game_format_id", "description",
            "min_cards", "max_cards", "max_copies", "is_singleton",
            "legal_sets", "banned_date_cutoff",
        }
        assert expected.issubset(columns)
        # Verificar que las columnas eliminadas NO existen
        assert "game_id" not in columns
        assert "code" not in columns
        assert "name" not in columns
        assert "is_active" not in columns

    def test_unique_constraint_game_format(self):
        """Constraint UNIQUE en game_format_id."""
        constraint_names = [
            c.name for c in RuleFormat.__table__.constraints
            if hasattr(c, "name") and c.name
        ]
        assert "uq_rule_format_game_format" in constraint_names

    def test_game_format_id_not_nullable(self):
        """game_format_id es NOT NULL."""
        col = RuleFormat.__table__.columns["game_format_id"]
        assert col.nullable is False

    def test_min_cards_not_nullable(self):
        col = RuleFormat.__table__.columns["min_cards"]
        assert col.nullable is False

    def test_index_on_game_format_id(self):
        """Índice en game_format_id para JOINs eficientes."""
        index_names = {idx.name for idx in RuleFormat.__table__.indexes}
        assert "idx_rule_format_game_format" in index_names


class TestRuleFormatConstraintModel:
    """Tests para el modelo RuleFormatConstraint."""

    def test_tablename(self):
        assert RuleFormatConstraint.__tablename__ == "rule_format_constraint"

    def test_columns_exist(self):
        columns = {c.name for c in RuleFormatConstraint.__table__.columns}
        expected = {"id", "format_id", "constraint_type", "constraint_value", "created_at"}
        assert expected.issubset(columns)

    def test_format_id_not_nullable(self):
        col = RuleFormatConstraint.__table__.columns["format_id"]
        assert col.nullable is False


class TestRuleBannedCardModel:
    """Tests para el modelo RuleBannedCard."""

    def test_tablename(self):
        assert RuleBannedCard.__tablename__ == "rule_banned_card"

    def test_columns_exist(self):
        columns = {c.name for c in RuleBannedCard.__table__.columns}
        expected = {
            "id", "format_id", "canonical_name", "ban_type",
            "reason", "announced_date", "effective_date",
        }
        assert expected.issubset(columns)

    def test_unique_constraint_format_name(self):
        constraint_names = [
            c.name for c in RuleBannedCard.__table__.constraints
            if hasattr(c, "name") and c.name
        ]
        assert "uq_banned_card_format_name" in constraint_names

    def test_indexes_exist(self):
        index_names = {idx.name for idx in RuleBannedCard.__table__.indexes}
        assert "idx_banned_card_format" in index_names
        assert "idx_banned_card_name" in index_names

    def test_canonical_name_max_length(self):
        col = RuleBannedCard.__table__.columns["canonical_name"]
        assert col.type.length == 300


class TestRuleCardLimitModel:
    """Tests para el modelo RuleCardLimit."""

    def test_tablename(self):
        assert RuleCardLimit.__tablename__ == "rule_card_limit"

    def test_columns_exist(self):
        columns = {c.name for c in RuleCardLimit.__table__.columns}
        expected = {"id", "format_id", "canonical_name", "max_copies", "reason"}
        assert expected.issubset(columns)

    def test_unique_constraint_format_name(self):
        constraint_names = [
            c.name for c in RuleCardLimit.__table__.constraints
            if hasattr(c, "name") and c.name
        ]
        assert "uq_card_limit_format_name" in constraint_names

    def test_indexes_exist(self):
        index_names = {idx.name for idx in RuleCardLimit.__table__.indexes}
        assert "idx_card_limit_format" in index_names
        assert "idx_card_limit_name" in index_names

    def test_max_copies_not_nullable(self):
        col = RuleCardLimit.__table__.columns["max_copies"]
        assert col.nullable is False
