"""Seed inicial de datos para Rule Engine Service.

Inserta juegos y formatos base (MTG + Lairen) de forma idempotente.
Los bans se cargan por separado vía ScryfallBanSync (Fase 4.4).
"""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
    """Insertar juego si no existe. Retorna (objeto, creado)."""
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


async def _upsert_format(
    session: AsyncSession, game_id: uuid.UUID, data: dict
) -> tuple[RuleFormat, bool]:
    """Insertar formato si no existe. Retorna (objeto, creado)."""
    result = await session.execute(
        select(RuleFormat).where(
            RuleFormat.game_id == game_id,
            RuleFormat.code == data["code"],
        )
    )
    fmt = result.scalar_one_or_none()

    if fmt is None:
        fmt = RuleFormat(
            id=uuid.uuid4(),
            game_id=game_id,
            code=data["code"],
            name=data["name"],
            description=data.get("description"),
            min_cards=data["min_cards"],
            max_cards=data.get("max_cards"),
            max_copies=data["max_copies"],
            is_singleton=data["is_singleton"],
            is_active=True,
        )
        session.add(fmt)
        await session.flush()
        logger.info("  ✓ Formato creado: %s/%s", data.get("game", "?"), data["name"])
        return fmt, True

    logger.info("  · Formato ya existe: %s", data["code"])
    return fmt, False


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

    Retorna estadísticas: games_created, formats_created, constraints_created.
    Seguro de ejecutar múltiples veces: no duplica datos existentes.
    """
    stats = {"games_created": 0, "formats_created": 0, "constraints_created": 0}

    async with get_session() as session:
        async with session.begin():

            # --- Juegos ---
            logger.info("Seeding juegos...")
            game_objects: dict[str, RuleGame] = {}
            for g in GAMES:
                game, created = await _upsert_game(session, g["code"], g["name"])
                game_objects[g["code"]] = game
                if created:
                    stats["games_created"] += 1

            # --- Formatos MTG ---
            mtg_game = game_objects["mtg"]
            logger.info("Seeding formatos MTG...")
            for fmt_data in MTG_FORMATS:
                fmt_data_with_game = {**fmt_data, "game": "mtg"}
                fmt, created = await _upsert_format(session, mtg_game.id, fmt_data_with_game)
                if created:
                    stats["formats_created"] += 1

                # Constraints del formato Commander (idempotente)
                if fmt_data["code"] == "commander":
                    for constraint in COMMANDER_CONSTRAINTS:
                        ok = await _upsert_constraint(
                            session,
                            fmt.id,
                            constraint["constraint_type"],
                            constraint["constraint_value"],
                        )
                        if ok:
                            stats["constraints_created"] += 1

    logger.info(
        "Seed finalizado — juegos: %d, formatos: %d, constraints: %d",
        stats["games_created"],
        stats["formats_created"],
        stats["constraints_created"],
    )
    return stats
