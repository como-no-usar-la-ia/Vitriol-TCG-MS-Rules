"""Modelos SQLAlchemy para Rule Engine Service.

Tablas:
- rule_game: Juegos soportados (mtg, pokemon, yugioh, lairen)
- rule_format: Extensión de game_format con reglas de validación
- rule_format_constraint: Restricciones específicas por formato
- rule_banned_card: Cartas prohibidas/restringidas por formato
- rule_card_limit: Límites especiales de copias por carta

Nota: rule_format tiene FK hacia game_format (mtcg-common) que es el
source of truth para code, name, is_active. Esto evita duplicación
de datos y permite que BFF/Flutter consulten game_format directamente.
"""

from __future__ import annotations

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
    """Juegos soportados por el Rule Engine.

    Nota: Esta tabla está sincronizada con game (mtcg-common) via code.
    El seed se encarga de mantener consistencia entre ambas.
    """

    __tablename__ = "rule_game"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class RuleFormat(Base):
    """Extensión de game_format con reglas de validación.

    code, name, is_active vienen de game_format via FK.
    Esta tabla solo contiene los campos específicos de validación.
    """

    __tablename__ = "rule_format"
    __table_args__ = (
        UniqueConstraint("game_format_id", name="uq_rule_format_game_format"),
        Index("idx_rule_format_game_format", "game_format_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # FK hacia game_format (source of truth para code, name, is_active)
    game_format_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("game_format.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Campos específicos de validación (NO duplicados)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    min_cards: Mapped[int] = mapped_column(Integer, nullable=False)
    max_cards: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_copies: Mapped[int] = mapped_column(Integer, default=4)
    is_singleton: Mapped[bool] = mapped_column(Boolean, default=False)
    legal_sets: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    banned_date_cutoff: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Relationships
    # game_format está en mtcg-common con otro Base, usamos relationship con viewonly
    # y accedemos via query con JOIN explícito en el repository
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
