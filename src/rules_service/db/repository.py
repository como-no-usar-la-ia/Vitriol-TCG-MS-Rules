"""Repository para acceso a datos del Rule Engine Service.

Operaciones de consulta sobre juegos, formatos, cartas prohibidas y límites.
"""

import logging
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rules_service.db.models import (
    RuleBannedCard,
    RuleCardLimit,
    RuleFormat,
    RuleFormatConstraint,
    RuleGame,
)

logger = logging.getLogger(__name__)


class RulesRepository:
    """Repository para datos de reglas."""

    def __init__(self, session: AsyncSession):
        self.session = session

    # === Juegos ===

    async def get_game_by_code(self, code: str) -> RuleGame | None:
        """Obtener juego por código (ej: 'mtg', 'lairen')."""
        result = await self.session.execute(
            select(RuleGame).where(RuleGame.code == code.lower())
        )
        return result.scalar_one_or_none()

    # === Formatos ===

    async def get_formats_by_game(
        self, game_id: UUID, active_only: bool = True
    ) -> list[RuleFormat]:
        """Obtener todos los formatos de un juego."""
        query = select(RuleFormat).where(RuleFormat.game_id == game_id)
        if active_only:
            query = query.where(RuleFormat.is_active.is_(True))
        query = query.order_by(RuleFormat.name)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_format_by_code(
        self, game_id: UUID, code: str
    ) -> RuleFormat | None:
        """Obtener formato por código dentro de un juego."""
        result = await self.session.execute(
            select(RuleFormat).where(
                RuleFormat.game_id == game_id,
                RuleFormat.code == code.lower(),
            )
        )
        return result.scalar_one_or_none()

    # === Cartas prohibidas ===

    async def get_banned_cards(
        self, format_id: UUID
    ) -> list[RuleBannedCard]:
        """Obtener cartas prohibidas de un formato."""
        query = (
            select(RuleBannedCard)
            .where(RuleBannedCard.format_id == format_id)
            .order_by(RuleBannedCard.canonical_name)
        )
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_banned_count(self, format_id: UUID) -> int:
        """Obtener cantidad de cartas prohibidas en un formato."""
        result = await self.session.execute(
            select(func.count(RuleBannedCard.id)).where(
                RuleBannedCard.format_id == format_id
            )
        )
        return result.scalar_one()

    async def is_card_banned(
        self, format_id: UUID, canonical_name: str
    ) -> RuleBannedCard | None:
        """Verificar si una carta está prohibida en un formato."""
        result = await self.session.execute(
            select(RuleBannedCard).where(
                RuleBannedCard.format_id == format_id,
                RuleBannedCard.canonical_name == canonical_name,
            )
        )
        return result.scalar_one_or_none()

    # === Límites de copias ===

    async def get_card_limit(
        self, format_id: UUID, canonical_name: str
    ) -> RuleCardLimit | None:
        """Obtener límite especial de copias para una carta."""
        result = await self.session.execute(
            select(RuleCardLimit).where(
                RuleCardLimit.format_id == format_id,
                RuleCardLimit.canonical_name == canonical_name,
            )
        )
        return result.scalar_one_or_none()

    # === Legalidad ===

    async def get_card_legality(
        self, game_id: UUID, card_name: str
    ) -> list[dict]:
        """Obtener legalidad de una carta en todos los formatos de un juego.

        Retorna lista de dicts con format_code, status, ban_reason.
        """
        formats = await self.get_formats_by_game(game_id)
        legalities = []

        for fmt in formats:
            banned = await self.is_card_banned(fmt.id, card_name)
            if banned:
                legalities.append({
                    "format_code": fmt.code,
                    "format_name": fmt.name,
                    "status": banned.ban_type,
                    "ban_reason": banned.reason,
                })
            else:
                legalities.append({
                    "format_code": fmt.code,
                    "format_name": fmt.name,
                    "status": "legal",
                    "ban_reason": None,
                })

        return legalities

    # === Constraints ===

    async def get_format_constraints(
        self, format_id: UUID
    ) -> list[RuleFormatConstraint]:
        """Obtener constraints de un formato."""
        result = await self.session.execute(
            select(RuleFormatConstraint).where(
                RuleFormatConstraint.format_id == format_id
            )
        )
        return list(result.scalars().all())

    # === Métodos para validación de mazos ===

    async def get_banned_card_names(self, format_id: UUID) -> set[str]:
        """Obtener nombres de cartas baneadas como set para lookup rápido."""
        banned = await self.get_banned_cards(format_id)
        return {b.canonical_name for b in banned}

    async def get_restricted_card_names(self, format_id: UUID) -> set[str]:
        """Obtener nombres de cartas restringidas (ban_type='restricted')."""
        result = await self.session.execute(
            select(RuleBannedCard).where(
                RuleBannedCard.format_id == format_id,
                RuleBannedCard.ban_type == "restricted",
            )
        )
        return {b.canonical_name for b in result.scalars().all()}

    async def get_card_limits_dict(self, format_id: UUID) -> dict[str, int]:
        """Obtener límites especiales de copias como dict {card_name: max_copies}."""
        result = await self.session.execute(
            select(RuleCardLimit).where(RuleCardLimit.format_id == format_id)
        )
        return {limit.canonical_name: limit.max_copies for limit in result.scalars().all()}

    async def get_format_constraints_dict(self, format_id: UUID) -> dict[str, dict]:
        """Obtener constraints como dict {constraint_type: constraint_value}."""
        constraints = await self.get_format_constraints(format_id)
        return {c.constraint_type: c.constraint_value for c in constraints}
