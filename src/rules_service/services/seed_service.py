"""Seed inicial de datos para Rule Engine Service.

Inserta juegos y formatos base (MTG + Lairen) de forma idempotente.
Los formatos se guardan en game_format (mtcg-common) y rule_format tiene FK.

Flujo:
1. Poblar game_format (tabla compartida en mtcg-common)
2. Poblar rule_format con FK hacia game_format + campos de validación
3. Poblar constraints específicos

Los bans de MTG se cargan por separado vía ScryfallBanSync.
Los bans de Lairen se cargan vía seed_lairen_bans() que lee de catalog_item.
"""

import json
import logging
import uuid
from datetime import date
from pathlib import Path

from mtcg_common.db.catalog import CatalogItem, Game, GameFormat
from sqlalchemy import Boolean as SaBoolean
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rules_service.database import get_session
from rules_service.db.models import RuleBannedCard, RuleFormat, RuleFormatConstraint, RuleGame

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).parent.parent.parent.parent / "data"

# ============================================================
# Datos maestros
# ============================================================

GAMES = [
    {"code": "mtg", "name": "Magic: The Gathering"},
    {"code": "lairen", "name": "Lairen TCG"},
]


def _load_lairen_formats() -> list[dict]:
    """Cargar formatos de Lairen desde data/lairen_formats.json."""
    path = _DATA_DIR / "lairen_formats.json"
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    return data["formats"]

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

            # --- 4. Lairen: juego, formatos y constraints ---
            logger.info("Obteniendo juego Lairen desde game (mtcg-common)...")
            lairen_result = await session.execute(select(Game).where(Game.code == "lairen"))
            lairen_game = lairen_result.scalar_one_or_none()

            if lairen_game is None:
                logger.warning(
                    "No se encontró el juego 'lairen' en la tabla game. "
                    "¿Se ejecutó el seed de Catalog con datos Lairen?"
                )
            else:
                rule_lairen, created = await _upsert_game(session, "lairen", "Lairen TCG")
                if created:
                    stats["games_created"] += 1

                logger.info("Seeding formatos Lairen desde JSON...")
                lairen_formats = _load_lairen_formats()
                for fmt_data in lairen_formats:
                    game_format, gf_created = await _upsert_game_format(
                        session,
                        lairen_game.id,
                        fmt_data["code"],
                        fmt_data["name"],
                    )
                    if gf_created:
                        stats["game_formats_created"] += 1

                    rule_format, rf_created = await _upsert_rule_format(
                        session,
                        game_format.id,
                        fmt_data,
                    )
                    if rf_created:
                        stats["rule_formats_created"] += 1

                    # Constraints específicos del formato
                    for constraint in fmt_data.get("constraints", []):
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


# ============================================================
# Bans de Lairen (desde catalog_item.attributes.prohibited)
# ============================================================

# Formatos Lairen que tienen ban list (según lairen_formats.json)
_LAIREN_BANNED_FORMATS = {"dominacion", "antiguo", "alianza"}


async def seed_lairen_bans() -> dict:
    """Insertar bans de Lairen desde catalog_item.attributes.prohibited.

    Lee las cartas con prohibited=true del catálogo y las inserta en
    rule_banned_card para los formatos que tienen ban list activa
    (dominacion, antiguo, alianza).

    Es idempotente: no duplica bans existentes (UniqueConstraint).
    """
    stats = {"formats_processed": 0, "bans_added": 0, "bans_skipped": 0}

    async with get_session() as session:
        async with session.begin():
            # Obtener juego Lairen
            game_result = await session.execute(
                select(Game).where(Game.code == "lairen")
            )
            lairen_game = game_result.scalar_one_or_none()
            if lairen_game is None:
                logger.error("No se encontró el juego 'lairen' en game")
                return stats

            # Obtener format_ids para los formatos con ban list
            fmt_result = await session.execute(
                select(GameFormat).where(GameFormat.game_id == lairen_game.id)
            )
            game_formats = {gf.code: gf for gf in fmt_result.scalars().all()}

            # Para cada formato con ban list, obtener su rule_format
            target_formats: dict[str, uuid.UUID] = {}
            for fmt_code in _LAIREN_BANNED_FORMATS:
                gf = game_formats.get(fmt_code)
                if gf is None:
                    logger.warning("Formato Lairen no encontrado: %s", fmt_code)
                    continue
                rf_result = await session.execute(
                    select(RuleFormat).where(RuleFormat.game_format_id == gf.id)
                )
                rf = rf_result.scalar_one_or_none()
                if rf:
                    target_formats[fmt_code] = rf.id

            if not target_formats:
                logger.warning("No se encontraron formatos Lairen con ban list")
                return stats

            # Buscar cartas prohibidas en catalog_item
            banned_cards_result = await session.execute(
                select(CatalogItem.canonical_name)
                .where(
                    CatalogItem.game_id == lairen_game.id,
                    CatalogItem.attributes["prohibited"]
                    .astext.cast(SaBoolean)
                    .is_(True),
                )
                .distinct()
            )
            banned_names = [row[0] for row in banned_cards_result.all()]
            logger.info(
                "Encontradas %d cartas prohibidas en catalog_item", len(banned_names)
            )

            today = date.today()
            for fmt_code, format_id in target_formats.items():
                stats["formats_processed"] += 1
                for card_name in banned_names:
                    # Verificar si ya existe
                    existing = await session.execute(
                        select(RuleBannedCard).where(
                            RuleBannedCard.format_id == format_id,
                            RuleBannedCard.canonical_name == card_name,
                        )
                    )
                    if existing.scalar_one_or_none() is not None:
                        stats["bans_skipped"] += 1
                        continue

                    session.add(
                        RuleBannedCard(
                            id=uuid.uuid4(),
                            format_id=format_id,
                            canonical_name=card_name,
                            ban_type="banned",
                            reason="Prohibida según catálogo oficial Lairen",
                            announced_date=today,
                        )
                    )
                    stats["bans_added"] += 1

                logger.info(
                    "  %s: %d bans insertados", fmt_code, stats["bans_added"]
                )

    logger.info(
        "Seed bans Lairen finalizado — formatos: %d, insertados: %d, omitidos: %d",
        stats["formats_processed"],
        stats["bans_added"],
        stats["bans_skipped"],
    )
    return stats
