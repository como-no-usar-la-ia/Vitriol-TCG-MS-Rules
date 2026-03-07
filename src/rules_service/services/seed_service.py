"""Seed inicial de datos para Rule Engine Service.

Inserta juegos y formatos base (MTG + Lairen) de forma idempotente.
Los formatos se guardan en game_format (mtcg-common) y rule_format tiene FK.

Flujo:
1. Poblar game_format (tabla compartida en mtcg-common)
2. Poblar rule_format con FK hacia game_format + campos de validación
3. Poblar constraints específicos

Los bans se cargan por separado vía ScryfallBanSync (Fase 4.4).
"""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mtcg_common.db.catalog import Game, GameFormat
from rules_service.database import get_session
from rules_service.db.models import RuleFormat, RuleFormatConstraint, RuleGame

logger = logging.getLogger(__name__)

# ============================================================
# Datos maestros
# ============================================================

GAMES = [
    {"code": "mtg", "name": "Magic: The Gathering"},
    {"code": "lairen", "name": "Lairen TCG"},
]

MTG_FORMATS = [
    {
        "code": "standard",
        "name": "Standard",
        "description": "Cartas de los últimos ~2 años (rotación anual)",
        "min_cards": 60,
        "max_cards": None,
        "max_copies": 4,
        "is_singleton": False,
    },
    {
        "code": "pioneer",
        "name": "Pioneer",
        "description": "Cartas desde 2012 (Return to Ravnica en adelante)",
        "min_cards": 60,
        "max_cards": None,
        "max_copies": 4,
        "is_singleton": False,
    },
    {
        "code": "modern",
        "name": "Modern",
        "description": "Cartas desde 2003 (8th Edition en adelante)",
        "min_cards": 60,
        "max_cards": None,
        "max_copies": 4,
        "is_singleton": False,
    },
    {
        "code": "legacy",
        "name": "Legacy",
        "description": "Formato eternal con acceso a casi toda la historia del juego",
        "min_cards": 60,
        "max_cards": None,
        "max_copies": 4,
        "is_singleton": False,
    },
    {
        "code": "vintage",
        "name": "Vintage",
        "description": "Formato eternal con muy pocas restricciones",
        "min_cards": 60,
        "max_cards": None,
        "max_copies": 4,
        "is_singleton": False,
    },
    {
        "code": "commander",
        "name": "Commander",
        "description": "Formato multiplayer singleton de 100 cartas con comandante legendario",
        "min_cards": 100,
        "max_cards": 100,
        "max_copies": 1,
        "is_singleton": True,
    },
    {
        "code": "pauper",
        "name": "Pauper",
        "description": "Solo cartas de rareza común de cualquier edición",
        "min_cards": 60,
        "max_cards": None,
        "max_copies": 4,
        "is_singleton": False,
    },
]

# Constraints específicos del formato Commander
COMMANDER_CONSTRAINTS = [
    {
        "constraint_type": "color_identity",
        "constraint_value": {"enabled": True},
    },
    {
        "constraint_type": "commander_required",
        "constraint_value": {"enabled": True, "min": 1, "max": 2},
    },
]


# ============================================================
# Helpers de upsert
# ============================================================


async def _upsert_game(session: AsyncSession, code: str, name: str) -> tuple[RuleGame, bool]:
    """Insertar juego en rule_game si no existe. Retorna (objeto, creado)."""
    result = await session.execute(select(RuleGame).where(RuleGame.code == code))
    game = result.scalar_one_or_none()

    if game is None:
        game = RuleGame(id=uuid.uuid4(), code=code, name=name, active=True)
        session.add(game)
        await session.flush()
        logger.info("  ✓ Juego creado: %s (%s)", name, code)
        return game, True

    logger.info("  · Juego ya existe: %s", code)
    return game, False


async def _upsert_game_format(
    session: AsyncSession, game_id: uuid.UUID, code: str, name: str
) -> tuple[GameFormat, bool]:
    """Insertar game_format si no existe. Retorna (objeto, creado)."""
    result = await session.execute(
        select(GameFormat).where(
            GameFormat.game_id == game_id,
            GameFormat.code == code,
        )
    )
    game_format = result.scalar_one_or_none()

    if game_format is None:
        game_format = GameFormat(
            id=uuid.uuid4(),
            game_id=game_id,
            code=code,
            name=name,
            is_active=True,
        )
        session.add(game_format)
        await session.flush()
        logger.info("  ✓ game_format creado: %s", name)
        return game_format, True

    logger.info("  · game_format ya existe: %s", code)
    return game_format, False


async def _upsert_rule_format(
    session: AsyncSession, game_format_id: uuid.UUID, data: dict
) -> tuple[RuleFormat, bool]:
    """Insertar rule_format si no existe. Retorna (objeto, creado)."""
    result = await session.execute(
        select(RuleFormat).where(RuleFormat.game_format_id == game_format_id)
    )
    rule_format = result.scalar_one_or_none()

    if rule_format is None:
        rule_format = RuleFormat(
            id=uuid.uuid4(),
            game_format_id=game_format_id,
            description=data.get("description"),
            min_cards=data["min_cards"],
            max_cards=data.get("max_cards"),
            max_copies=data["max_copies"],
            is_singleton=data["is_singleton"],
        )
        session.add(rule_format)
        await session.flush()
        logger.info("  ✓ rule_format creado: %s", data["name"])
        return rule_format, True

    logger.info("  · rule_format ya existe para: %s", data["code"])
    return rule_format, False


async def _upsert_constraint(
    session: AsyncSession,
    format_id: uuid.UUID,
    constraint_type: str,
    constraint_value: dict,
) -> bool:
    """Insertar constraint si no existe. Retorna True si fue creado."""
    result = await session.execute(
        select(RuleFormatConstraint).where(
            RuleFormatConstraint.format_id == format_id,
            RuleFormatConstraint.constraint_type == constraint_type,
        )
    )
    if result.scalar_one_or_none() is None:
        session.add(
            RuleFormatConstraint(
                id=uuid.uuid4(),
                format_id=format_id,
                constraint_type=constraint_type,
                constraint_value=constraint_value,
            )
        )
        logger.info("  ✓ Constraint creado: %s", constraint_type)
        return True

    return False


# ============================================================
# Función principal
# ============================================================


async def seed_initial_data() -> dict:
    """Insertar datos iniciales de forma idempotente.

    Flujo:
    1. Poblar rule_game (sincronizado con game de mtcg-common)
    2. Poblar game_format en mtcg-common (source of truth para code/name/is_active)
    3. Poblar rule_format con FK hacia game_format + campos de validación
    4. Poblar constraints específicos

    Retorna estadísticas: games_created, formats_created, constraints_created.
    Seguro de ejecutar múltiples veces: no duplica datos existentes.
    """
    stats = {
        "games_created": 0,
        "game_formats_created": 0,
        "rule_formats_created": 0,
        "constraints_created": 0,
    }

    async with get_session() as session:
        async with session.begin():

            # --- 1. Obtener juego MTG desde game (mtcg-common) ---
            logger.info("Obteniendo juegos desde game (mtcg-common)...")
            game_result = await session.execute(select(Game).where(Game.code == "mtg"))
            mtg_game = game_result.scalar_one_or_none()

            if mtg_game is None:
                logger.error("No se encontró el juego 'mtg' en la tabla game. ¿Se ejecutó el seed de Catalog?")
                return stats

            # --- 2. Sincronizar rule_game (para consistencia) ---
            logger.info("Sincronizando rule_game...")
            rule_game, created = await _upsert_game(session, "mtg", "Magic: The Gathering")
            if created:
                stats["games_created"] += 1

            # --- 3. Poblar game_format y rule_format ---
            logger.info("Seeding formatos MTG...")
            for fmt_data in MTG_FORMATS:
                # 3a. Crear/obtener game_format
                game_format, gf_created = await _upsert_game_format(
                    session,
                    mtg_game.id,
                    fmt_data["code"],
                    fmt_data["name"],
                )
                if gf_created:
                    stats["game_formats_created"] += 1

                # 3b. Crear/obtener rule_format con FK
                rule_format, rf_created = await _upsert_rule_format(
                    session,
                    game_format.id,
                    fmt_data,
                )
                if rf_created:
                    stats["rule_formats_created"] += 1

                # 3c. Constraints del formato Commander (idempotente)
                if fmt_data["code"] == "commander":
                    for constraint in COMMANDER_CONSTRAINTS:
                        ok = await _upsert_constraint(
                            session,
                            rule_format.id,
                            constraint["constraint_type"],
                            constraint["constraint_value"],
                        )
                        if ok:
                            stats["constraints_created"] += 1

    logger.info(
        "Seed finalizado — juegos: %d, game_formats: %d, rule_formats: %d, constraints: %d",
        stats["games_created"],
        stats["game_formats_created"],
        stats["rule_formats_created"],
        stats["constraints_created"],
    )
    return stats
