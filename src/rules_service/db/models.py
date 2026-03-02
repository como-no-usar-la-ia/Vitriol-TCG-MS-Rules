"""Modelos SQLAlchemy para Rule Engine Service.

Tablas:
- rule_game: Juegos soportados (mtg, pokemon, yugioh, lairen)
- rule_format: Formatos de juego (standard, modern, commander)
- rule_format_constraint: Restricciones específicas por formato
- rule_banned_card: Cartas prohibidas/restringidas por formato
- rule_card_limit: Límites especiales de copias por carta
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rules_service.database import Base


class RuleGame(Base):
    """Juegos soportados por el Rule Engine."""

    __tablename__ = "rule_game"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    formats: Mapped[list["RuleFormat"]] = relationship(back_populates="game")


class RuleFormat(Base):
    """Formatos de juego (Standard, Modern, Commander, etc.)."""

    __tablename__ = "rule_format"
    __table_args__ = (
        UniqueConstraint("game_id", "code", name="uq_rule_format_game_code"),
        Index("idx_format_game", "game_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    game_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rule_game.id"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    min_cards: Mapped[int] = mapped_column(Integer, nullable=False)
    max_cards: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_copies: Mapped[int] = mapped_column(Integer, default=4)
    is_singleton: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    legal_sets: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    banned_date_cutoff: Mapped[date | None] = mapped_column(Date, nullable=True)

    game: Mapped["RuleGame"] = relationship(back_populates="formats")
    constraints: Mapped[list["RuleFormatConstraint"]] = relationship(
        back_populates="format"
    )
    banned_cards: Mapped[list["RuleBannedCard"]] = relationship(
        back_populates="format"
    )
    card_limits: Mapped[list["RuleCardLimit"]] = relationship(
        back_populates="format"
    )


class RuleFormatConstraint(Base):
    """Reglas específicas por formato (color_identity, commander_required, etc.)."""

    __tablename__ = "rule_format_constraint"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    format_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rule_format.id", ondelete="CASCADE"),
        nullable=False,
    )
    constraint_type: Mapped[str] = mapped_column(String(50), nullable=False)
    constraint_value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

    format: Mapped["RuleFormat"] = relationship(back_populates="constraints")


class RuleBannedCard(Base):
    """Cartas prohibidas/restringidas por formato."""

    __tablename__ = "rule_banned_card"
    __table_args__ = (
        UniqueConstraint(
            "format_id", "canonical_name", name="uq_banned_card_format_name"
        ),
        Index("idx_banned_card_format", "format_id"),
        Index("idx_banned_card_name", "canonical_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    format_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rule_format.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_name: Mapped[str] = mapped_column(String(300), nullable=False)
    ban_type: Mapped[str] = mapped_column(String(20), default="banned")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    announced_date: Mapped[date] = mapped_column(Date, nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    format: Mapped["RuleFormat"] = relationship(back_populates="banned_cards")


class RuleCardLimit(Base):
    """Límites especiales de copias por carta (ej: Seven Dwarves = 7)."""

    __tablename__ = "rule_card_limit"
    __table_args__ = (
        UniqueConstraint(
            "format_id", "canonical_name", name="uq_card_limit_format_name"
        ),
        Index("idx_card_limit_format", "format_id"),
        Index("idx_card_limit_name", "canonical_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    format_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rule_format.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_name: Mapped[str] = mapped_column(String(300), nullable=False)
    max_copies: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    format: Mapped["RuleFormat"] = relationship(back_populates="card_limits")
