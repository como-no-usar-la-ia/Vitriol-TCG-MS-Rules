"""Endpoints HTTP para Rule Engine Service."""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status

from rules_service.api.dependencies import DbSessionDep
from rules_service.api.schemas import (
    BannedCard,
    BannedListResponse,
    CardLegality,
    CardLegalityResponse,
    DeckValidationRequest,
    DeckValidationResponse,
    FormatDetailResponse,
    FormatInfo,
    FormatListResponse,
    HealthResponse,
)
from rules_service.db.repository import RulesRepository
from rules_service.services.validator import MTGRuleValidator

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/rules", tags=["Rules"])
health_router = APIRouter(tags=["Health"])


@health_router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check del servicio."""
    return HealthResponse(timestamp=datetime.now(timezone.utc))


@router.get("/{game_code}/formats", response_model=FormatListResponse)
async def list_formats(game_code: str, session: DbSessionDep):
    """Listar formatos de un juego."""
    repo = RulesRepository(session)

    # Verificar que el juego existe
    game = await repo.get_game_by_code(game_code)
    if not game:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Juego '{game_code}' no encontrado",
        )

    formats = await repo.get_formats_by_game_code(game_code)
    format_list = []
    for fmt in formats:
        banned_count = await repo.get_banned_count(fmt.id)
        # Acceder a atributos de game_format (poblados por el JOIN)
        format_list.append(
            FormatInfo(
                code=fmt._gf_code,
                name=fmt._gf_name,
                description=fmt.description,
                min_cards=fmt.min_cards,
                max_cards=fmt.max_cards,
                max_copies=fmt.max_copies,
                is_singleton=fmt.is_singleton,
                banned_count=banned_count,
            )
        )

    return FormatListResponse(game=game_code, formats=format_list)


@router.get("/{game_code}/formats/{format_code}", response_model=FormatDetailResponse)
async def get_format_detail(game_code: str, format_code: str, session: DbSessionDep):
    """Obtener detalle de un formato."""
    repo = RulesRepository(session)

    # Verificar que el juego existe
    game = await repo.get_game_by_code(game_code)
    if not game:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Juego '{game_code}' no encontrado",
        )

    fmt = await repo.get_format_by_code(game_code, format_code)
    if not fmt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Formato '{format_code}' no encontrado en '{game_code}'",
        )

    banned_count = await repo.get_banned_count(fmt.id)
    # Acceder a atributos de game_format (poblados por el JOIN)
    return FormatDetailResponse(
        code=fmt._gf_code,
        name=fmt._gf_name,
        description=fmt.description,
        min_cards=fmt.min_cards,
        max_cards=fmt.max_cards,
        max_copies=fmt.max_copies,
        is_singleton=fmt.is_singleton,
        is_active=fmt._gf_is_active,
        banned_count=banned_count,
        legal_sets=fmt.legal_sets,
        banned_date_cutoff=fmt.banned_date_cutoff,
    )


@router.get("/{game_code}/banned/{format_code}", response_model=BannedListResponse)
async def list_banned_cards(game_code: str, format_code: str, session: DbSessionDep):
    """Listar cartas prohibidas de un formato."""
    repo = RulesRepository(session)

    # Verificar que el juego existe
    game = await repo.get_game_by_code(game_code)
    if not game:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Juego '{game_code}' no encontrado",
        )

    fmt = await repo.get_format_by_code(game_code, format_code)
    if not fmt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Formato '{format_code}' no encontrado en '{game_code}'",
        )

    banned = await repo.get_banned_cards(fmt.id)
    banned_list = [
        BannedCard(
            canonical_name=b.canonical_name,
            ban_type=b.ban_type,
            reason=b.reason,
            announced_date=b.announced_date,
            effective_date=b.effective_date,
        )
        for b in banned
    ]

    return BannedListResponse(
        game=game_code,
        format=format_code,
        banned=banned_list,
        total=len(banned_list),
    )


@router.get("/{game_code}/legality/{card_name}", response_model=CardLegalityResponse)
async def get_card_legality(game_code: str, card_name: str, session: DbSessionDep):
    """Obtener legalidad de una carta en todos los formatos de un juego."""
    repo = RulesRepository(session)

    # Verificar que el juego existe
    game = await repo.get_game_by_code(game_code)
    if not game:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Juego '{game_code}' no encontrado",
        )

    legalities_data = await repo.get_card_legality(game_code, card_name)
    legalities = [
        CardLegality(
            format_code=leg["format_code"],
            format_name=leg["format_name"],
            status=leg["status"],
            ban_reason=leg["ban_reason"],
        )
        for leg in legalities_data
    ]

    return CardLegalityResponse(
        card_name=card_name,
        game=game_code,
        legalities=legalities,
    )


@router.post("/{game_code}/validate-deck", response_model=DeckValidationResponse)
async def validate_deck(
    game_code: str,
    request: DeckValidationRequest,
    session: DbSessionDep,
):
    """Validar un mazo contra las reglas de un formato.

    El request debe incluir:
    - format_code: código del formato (ej: "standard", "commander")
    - cards: lista de cartas con canonical_name, quantity, y opcionalmente
      is_commander, is_sideboard, color_identity, type_line

    Para formatos con commander, especificar el commander con is_commander=True
    o commander_name en el request.
    """
    validator = MTGRuleValidator(session)
    return await validator.validate(game_code, request)
