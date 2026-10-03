"""Repository para acceso a datos del Rule Engine Service.

Operaciones de consulta sobre juegos, formatos, cartas prohibidas y límites.
Los formatos usan JOIN hacia game_format (mtcg-common) para code, name, is_active.
"""

import logging
from uuid import UUID

from mtcg_common.db.catalog import Game, GameFormat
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

    async def get_game_id_by_code(self, code: str) -> UUID | None:
        """Obtener ID de juego desde tabla game (mtcg-common) por código.

        Args:
            code: Código del juego (ej: 'mtg', 'lairen')

        Returns:
            UUID del juego o None si no existe
        """
        result = await self.session.execute(
            select(Game.id).where(Game.code == code.lower())
        )
        return result.scalar_one_or_none()

    async def get_formats_by_game_code(
        self, game_code: str, active_only: bool = True
    ) -> list[RuleFormat]:
        """Obtener todos los formatos de un juego con datos de game_format.

        Los datos de game_format (code, name, is_active) se agregan como
        atributos dinámicos a cada objeto RuleFormat.

        Args:
            game_code: Código del juego (ej: 'mtg', 'lairen')
            active_only: Si True, solo retorna formatos activos

        Returns:
            Lista de RuleFormat con atributos game_format_* poblados
        """
        query = (
            select(
                RuleFormat,
                GameFormat.code.label("gf_code"),
                GameFormat.name.label("gf_name"),
                GameFormat.is_active.label("gf_is_active"),
            )
            .join(GameFormat, RuleFormat.game_format_id == GameFormat.id)
            .join(Game, GameFormat.game_id == Game.id)
            .where(Game.code == game_code.lower())
        )
        if active_only:
            query = query.where(GameFormat.is_active.is_(True))
        query = query.order_by(GameFormat.name)
        result = await self.session.execute(query)

        formats = []
        for row in result:
            fmt = row[0]  # RuleFormat object
            # Agregar atributos de game_format dinámicamente
            fmt._gf_code = row.gf_code
            fmt._gf_name = row.gf_name
            fmt._gf_is_active = row.gf_is_active
            formats.append(fmt)
        return formats

    async def get_format_by_code(
        self, game_code: str, format_code: str
    ) -> RuleFormat | None:
        """Obtener formato por código dentro de un juego.

        Los datos de game_format (code, name, is_active) se agregan como
        atributos dinámicos al objeto RuleFormat.

        Args:
            game_code: Código del juego (ej: 'mtg', 'lairen')
            format_code: Código del formato (ej: 'standard', 'commander')

        Returns:
            RuleFormat con atributos game_format_* poblados o None si no existe
        """
        result = await self.session.execute(
            select(
                RuleFormat,
                GameFormat.code.label("gf_code"),
                GameFormat.name.label("gf_name"),
                GameFormat.is_active.label("gf_is_active"),
            )
            .join(GameFormat, RuleFormat.game_format_id == GameFormat.id)
            .join(Game, GameFormat.game_id == Game.id)
            .where(
                Game.code == game_code.lower(),
                GameFormat.code == format_code.lower(),
            )
        )
        row = result.first()
        if row is None:
            return None
        fmt = row[0]  # RuleFormat object
        # Agregar atributos de game_format dinámicamente
        fmt._gf_code = row.gf_code
        fmt._gf_name = row.gf_name
        fmt._gf_is_active = row.gf_is_active
        return fmt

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
        self, game_code: str, card_name: str
    ) -> list[dict]:
        """Obtener legalidad de una carta en todos los formatos de un juego.

        Args:
            game_code: Código del juego (ej: 'mtg', 'lairen')
            card_name: Nombre canónico de la carta

        Returns:
            Lista de dicts con format_code, format_name, status, ban_reason
        """
        formats = await self.get_formats_by_game_code(game_code)
        legalities = []

        for fmt in formats:
            banned = await self.is_card_banned(fmt.id, card_name)
            # Obtener code y name desde atributos de game_format (poblados por JOIN)
            if banned:
                legalities.append({
                    "format_code": fmt._gf_code,
                    "format_name": fmt._gf_name,
                    "status": banned.ban_type,
                    "ban_reason": banned.reason,
                })
            else:
                legalities.append({
                    "format_code": fmt._gf_code,
                    "format_name": fmt._gf_name,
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
