"""Endpoints de administración para Rule Engine Service."""

import logging
from datetime import date

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, select

from rules_service.api.dependencies import DbSessionDep
from rules_service.api.schemas import (
    AddBanRequest,
    AddBanResponse,
    RemoveBanResponse,
    SyncResponse,
)
from rules_service.db.models import RuleBannedCard, RuleFormat, RuleGame
from rules_service.db.repository import RulesRepository
from rules_service.services.sync_service import ScryfallBanSync

logger = logging.getLogger(__name__)

admin_router = APIRouter(prefix="/rules/admin", tags=["Admin"])


@admin_router.post("/banned", response_model=AddBanResponse, status_code=status.HTTP_201_CREATED)
async def add_banned_card(request: AddBanRequest, session: DbSessionDep):
    """Agregar una carta prohibida a un formato.

    Si la carta ya está prohibida en el formato, actualiza la información.

    Requiere autenticación de admin (pendiente implementar).
    """
    repo = RulesRepository(session)

    # Verificar juego
    game = await repo.get_game_by_code(request.game_code)
    if not game:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Juego '{request.game_code}' no encontrado",
        )

    # Verificar formato
    fmt = await repo.get_format_by_code(game.id, request.format_code)
    if not fmt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Formato '{request.format_code}' no encontrado en '{request.game_code}'",
        )

    # Verificar si ya existe
    existing = await repo.is_card_banned(fmt.id, request.canonical_name)

    if existing:
        # Actualizar existente
        existing.ban_type = request.ban_type
        existing.reason = request.reason
        existing.announced_date = request.announced_date or date.today()
        existing.effective_date = request.effective_date
        await session.commit()
        await session.refresh(existing)

        logger.info(
            f"Ban actualizado: {request.canonical_name} en {request.format_code} "
            f"({request.ban_type})"
        )

        return AddBanResponse(
            id=str(existing.id),
            game=request.game_code,
            format=request.format_code,
            canonical_name=existing.canonical_name,
            ban_type=existing.ban_type,
            reason=existing.reason,
            announced_date=existing.announced_date,
            effective_date=existing.effective_date,
            created=False,
        )

    # Crear nuevo
    new_ban = RuleBannedCard(
        format_id=fmt.id,
        canonical_name=request.canonical_name,
        ban_type=request.ban_type,
        reason=request.reason,
        announced_date=request.announced_date or date.today(),
        effective_date=request.effective_date,
    )
    session.add(new_ban)
    await session.commit()
    await session.refresh(new_ban)

    logger.info(
        f"Ban creado: {request.canonical_name} en {request.format_code} "
        f"({request.ban_type})"
    )

    return AddBanResponse(
        id=str(new_ban.id),
        game=request.game_code,
        format=request.format_code,
        canonical_name=new_ban.canonical_name,
        ban_type=new_ban.ban_type,
        reason=new_ban.reason,
        announced_date=new_ban.announced_date,
        effective_date=new_ban.effective_date,
        created=True,
    )


@admin_router.delete("/banned/{ban_id}", response_model=RemoveBanResponse)
async def remove_banned_card(ban_id: str, session: DbSessionDep):
    """Remover una carta prohibida por ID.

    Requiere autenticación de admin (pendiente implementar).
    """
    from uuid import UUID

    try:
        ban_uuid = UUID(ban_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"ID inválido: {ban_id}",
        )

    # Buscar el ban
    result = await session.execute(
        select(RuleBannedCard).where(RuleBannedCard.id == ban_uuid)
    )
    ban = result.scalar_one_or_none()

    if not ban:
        return RemoveBanResponse(
            id=ban_id,
            removed=False,
            message=f"Ban con ID {ban_id} no encontrado",
        )

    # Guardar info antes de eliminar
    card_name = ban.canonical_name

    await session.delete(ban)
    await session.commit()

    logger.info(f"Ban removido: {card_name} (ID: {ban_id})")

    return RemoveBanResponse(
        id=ban_id,
        removed=True,
        message=f"Carta '{card_name}' removida de la lista de bans",
    )


@admin_router.post("/sync/{game_code}", response_model=SyncResponse)
async def sync_bans_from_scryfall(game_code: str, session: DbSessionDep):
    """Sincronizar bans desde Scryfall API.

    Este endpoint dispara la sincronización manualmente.
    Para sincronización automática, usar el CLI: `python -m rules_service.main sync-bans`

    Requiere autenticación de admin (pendiente implementar).
    """
    if game_code.lower() != "mtg":
        return SyncResponse(
            game=game_code,
            status="error",
            error=f"Sync no implementado para juego: {game_code}",
        )

    sync = ScryfallBanSync(session)

    try:
        stats = await sync.sync_bans(game_code)
    except Exception as e:
        logger.error(f"Error en sync: {e}")
        return SyncResponse(
            game=game_code,
            status="error",
            error=str(e),
        )

    if "error" in stats:
        return SyncResponse(
            game=game_code,
            status="error",
            error=stats["error"],
        )

    return SyncResponse(
        game=game_code,
        status="success",
        stats=stats,
    )
