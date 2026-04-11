"""Schemas Pydantic para la API del Rule Engine Service."""

from datetime import date, datetime, timezone

from pydantic import BaseModel, Field


class FormatInfo(BaseModel):
    """Información de un formato de juego."""

    code: str
    name: str
    description: str | None = None
    min_cards: int
    max_cards: int | None = None
    max_copies: int
    is_singleton: bool
    banned_count: int = 0


class FormatListResponse(BaseModel):
    """Respuesta con lista de formatos de un juego."""

    game: str
    formats: list[FormatInfo]


class FormatDetailResponse(BaseModel):
    """Detalle completo de un formato."""

    code: str
    name: str
    description: str | None = None
    min_cards: int
    max_cards: int | None = None
    max_copies: int
    is_singleton: bool
    is_active: bool
    banned_count: int = 0
    legal_sets: list | None = None
    banned_date_cutoff: date | None = None


class BannedCard(BaseModel):
    """Información de una carta prohibida."""

    canonical_name: str
    ban_type: str
    reason: str | None = None
    announced_date: date
    effective_date: date | None = None


class BannedListResponse(BaseModel):
    """Respuesta con lista de cartas prohibidas de un formato."""

    game: str
    format: str
    banned: list[BannedCard]
    total: int


class CardLegality(BaseModel):
    """Legalidad de una carta en un formato específico."""

    format_code: str
    format_name: str
    status: str
    ban_reason: str | None = None


class CardLegalityResponse(BaseModel):
    """Respuesta con legalidad de una carta en todos los formatos."""

    card_name: str
    game: str
    legalities: list[CardLegality]


class HealthResponse(BaseModel):
    """Respuesta de health check."""

    status: str = "healthy"
    service: str = "rules-service"
    version: str = "0.1.0"
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


# === Schemas para validación de mazos ===


class DeckCard(BaseModel):
    """Carta en un mazo para validar."""

    canonical_name: str = Field(..., min_length=1, max_length=300)
    quantity: int = Field(default=1, ge=1)
    is_commander: bool = False
    is_sideboard: bool = False
    color_identity: list[str] = Field(default_factory=list)
    type_line: str | None = None
    rarity: str | None = None
    subtypes: list[str] = Field(default_factory=list)
    supertype: str | None = None


class DeckValidationRequest(BaseModel):
    """Request para validar un mazo."""

    format_code: str = Field(..., min_length=1, max_length=50)
    cards: list[DeckCard] = Field(..., min_length=1)
    commander_name: str | None = None


class ValidationError(BaseModel):
    """Error de validación de una carta o regla."""

    code: str
    card_name: str | None = None
    message: str
    severity: str = "error"
    details: dict = Field(default_factory=dict)


class DeckValidationStats(BaseModel):
    """Estadísticas del mazo validado."""

    total_cards: int
    unique_cards: int
    main_deck_cards: int
    sideboard_cards: int
    commander: str | None = None


class DeckValidationResponse(BaseModel):
    """Respuesta de validación de mazo."""

    valid: bool
    format: str
    game: str
    errors: list[ValidationError] = Field(default_factory=list)
    warnings: list[ValidationError] = Field(default_factory=list)
    stats: DeckValidationStats


# === Schemas para Admin ===


class AddBanRequest(BaseModel):
    """Request para agregar una carta prohibida."""

    game_code: str = Field(..., min_length=1, max_length=20)
    format_code: str = Field(..., min_length=1, max_length=50)
    canonical_name: str = Field(..., min_length=1, max_length=300)
    ban_type: str = Field(default="banned", pattern="^(banned|restricted|suspended)$")
    reason: str | None = None
    announced_date: date | None = None
    effective_date: date | None = None


class AddBanResponse(BaseModel):
    """Respuesta al agregar una carta prohibida."""

    id: str
    game: str
    format: str
    canonical_name: str
    ban_type: str
    reason: str | None
    announced_date: date
    effective_date: date | None
    created: bool  # True si fue creado, False si ya existía


class RemoveBanResponse(BaseModel):
    """Respuesta al remover una carta prohibida."""

    id: str
    removed: bool
    message: str


class SyncResponse(BaseModel):
    """Respuesta de sincronización de bans."""

    game: str
    status: str  # "success", "error"
    stats: dict | None = None
    error: str | None = None
