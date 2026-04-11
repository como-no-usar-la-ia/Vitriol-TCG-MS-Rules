"""MTG Rule Validator - Valida mazos contra reglas de formatos.

Lee las reglas desde la base de datos (RuleFormat, RuleBannedCard, RuleCardLimit)
en lugar de tenerlas hardcodeadas.
"""

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from rules_service.api.schemas import (
    DeckCard,
    DeckValidationRequest,
    DeckValidationResponse,
    DeckValidationStats,
    ValidationError,
)
from rules_service.db.repository import RulesRepository

logger = logging.getLogger(__name__)


# Tierras básicas exentas del límite de copias
BASIC_LANDS = frozenset({
    "Plains", "Island", "Swamp", "Mountain", "Forest",
    "Snow-Covered Plains", "Snow-Covered Island", "Snow-Covered Swamp",
    "Snow-Covered Mountain", "Snow-Covered Forest",
    "Wastes",  # Tierra básica incolora
})


def is_basic_land(card_name: str) -> bool:
    """Verificar si una carta es tierra básica."""
    return card_name in BASIC_LANDS


class MTGRuleValidator:
    """Validador de mazos MTG que consulta reglas desde la DB."""

    def __init__(self, session: AsyncSession):
        """Inicializar validador.

        Args:
            session: Sesión de base de datos
        """
        self._repo = RulesRepository(session)

    async def validate(
        self,
        game_code: str,
        request: DeckValidationRequest,
    ) -> DeckValidationResponse:
        """Validar un mazo contra las reglas de un formato.

        Args:
            game_code: Código del juego (ej: "mtg")
            request: Request con formato y lista de cartas

        Returns:
            DeckValidationResponse con errores, warnings y stats
        """
        errors: list[ValidationError] = []
        warnings: list[ValidationError] = []

        # 1. Verificar que el juego existe
        game = await self._repo.get_game_by_code(game_code)
        if not game:
            return DeckValidationResponse(
                valid=False,
                format=request.format_code,
                game=game_code,
                errors=[ValidationError(
                    code="GAME_NOT_FOUND",
                    message=f"Juego '{game_code}' no encontrado",
                    severity="error",
                )],
                warnings=[],
                stats=DeckValidationStats(
                    total_cards=0,
                    unique_cards=0,
                    main_deck_cards=0,
                    sideboard_cards=0,
                    commander=None,
                ),
            )

        # 2. Obtener formato usando game_code
        fmt = await self._repo.get_format_by_code(game_code, request.format_code)
        if not fmt:
            return DeckValidationResponse(
                valid=False,
                format=request.format_code,
                game=game_code,
                errors=[ValidationError(
                    code="FORMAT_NOT_FOUND",
                    message=f"Formato '{request.format_code}' no encontrado en '{game_code}'",
                    severity="error",
                )],
                warnings=[],
                stats=DeckValidationStats(
                    total_cards=0,
                    unique_cards=0,
                    main_deck_cards=0,
                    sideboard_cards=0,
                    commander=None,
                ),
            )

        # 3. Preparar datos
        main_deck = [c for c in request.cards if not c.is_sideboard]
        sideboard = [c for c in request.cards if c.is_sideboard]
        total_main = sum(c.quantity for c in main_deck)
        total_sideboard = sum(c.quantity for c in sideboard)

        # 4. Obtener datos de reglas desde DB
        banned_names = await self._repo.get_banned_card_names(fmt.id)
        restricted_names = await self._repo.get_restricted_card_names(fmt.id)
        card_limits = await self._repo.get_card_limits_dict(fmt.id)
        constraints = await self._repo.get_format_constraints_dict(fmt.id)

        # Obtener code/name desde atributos de game_format (poblados por JOIN)
        format_code = fmt._gf_code
        format_name = fmt._gf_name

        # 5. Validar tamaño del mazo
        size_errors = self._validate_deck_size(total_main, fmt)
        errors.extend(size_errors)

        # 5b. Validar tamaño de sideboard
        max_sideboard = constraints.get("max_sideboard", {}).get("value", 15)
        if total_sideboard > 0 and total_sideboard > max_sideboard:
            errors.append(ValidationError(
                code="SIDEBOARD_TOO_LARGE",
                message=f"El sideboard tiene {total_sideboard} cartas, el máximo es {max_sideboard}",
                severity="error",
                details={"actual": total_sideboard, "maximum": max_sideboard},
            ))

        # 6. Calcular totales de cartas restringidas (main + sideboard combinados)
        restricted_totals: dict[str, int] = {}
        for card in request.cards:
            if card.canonical_name in restricted_names:
                restricted_totals[card.canonical_name] = (
                    restricted_totals.get(card.canonical_name, 0) + card.quantity
                )

        for name, total in restricted_totals.items():
            if total > 1:
                errors.append(ValidationError(
                    code="RESTRICTED_CARD",
                    card_name=name,
                    message=f"'{name}' está restringida a 1 copia en {format_name} (main + sideboard)",
                    severity="error",
                    details={"actual": total, "maximum": 1},
                ))

        # 7. Validar cada carta
        commander = self._find_commander(request.cards, request.commander_name)

        for card in request.cards:
            # Carta baneada
            if card.canonical_name in banned_names:
                errors.append(ValidationError(
                    code="BANNED_CARD",
                    card_name=card.canonical_name,
                    message=f"'{card.canonical_name}' está prohibida en {format_name}",
                    severity="error",
                    details={"format": format_name},
                ))

            # Límite de copias
            copy_errors = self._validate_card_copies(
                card, fmt, card_limits, not fmt.is_singleton
            )
            errors.extend(copy_errors)

        # 8. Validaciones especiales de Commander

        if constraints.get("color_identity", {}).get("enabled", False):
            color_errors = self._validate_color_identity(
                main_deck, commander, constraints
            )
            errors.extend(color_errors)

        # Validar commander requirements
        if constraints.get("commander_required", {}).get("enabled", False):
            commander_errors = self._validate_commander(commander, fmt)
            errors.extend(commander_errors)

        # 9. Validaciones de constraints genéricos (Lairen, etc.)
        guardian = None

        if constraints.get("guardian_required", {}).get("enabled", False):
            guardian_errors, guardian = self._validate_guardian_required(
                main_deck, constraints
            )
            errors.extend(guardian_errors)

        if constraints.get("single_tribe", {}).get("enabled", False):
            tribe_errors = self._validate_single_tribe(
                main_deck, constraints, guardian=guardian
            )
            errors.extend(tribe_errors)

        if constraints.get("rarity_restriction", {}).get("enabled", False):
            rarity_errors = self._validate_rarity_restriction(
                request.cards, constraints
            )
            errors.extend(rarity_errors)

        # Construir stats
        stats = DeckValidationStats(
            total_cards=total_main + total_sideboard,
            unique_cards=len(request.cards),
            main_deck_cards=total_main,
            sideboard_cards=total_sideboard,
            commander=commander.canonical_name if commander else None,
        )

        return DeckValidationResponse(
            valid=len(errors) == 0,
            format=format_code,
            game=game_code,
            errors=errors,
            warnings=warnings,
            stats=stats,
        )

    def _validate_deck_size(
        self, total_cards: int, fmt
    ) -> list[ValidationError]:
        """Validar tamaño del mazo."""
        errors = []

        if total_cards < fmt.min_cards:
            errors.append(ValidationError(
                code="DECK_TOO_SMALL",
                message=f"El mazo tiene {total_cards} cartas, el mínimo es {fmt.min_cards}",
                severity="error",
                details={"actual": total_cards, "required": fmt.min_cards},
            ))

        if fmt.max_cards and total_cards > fmt.max_cards:
            errors.append(ValidationError(
                code="DECK_TOO_LARGE",
                message=f"El mazo tiene {total_cards} cartas, el máximo es {fmt.max_cards}",
                severity="error",
                details={"actual": total_cards, "maximum": fmt.max_cards},
            ))

        return errors

    def _validate_card_copies(
        self,
        card: DeckCard,
        fmt,
        card_limits: dict[str, int],
        allow_multiple: bool,
    ) -> list[ValidationError]:
        """Validar cantidad de copias de una carta."""
        errors = []

        # Las tierras básicas están exentas
        if is_basic_land(card.canonical_name):
            return errors

        # Verificar límite especial
        if card.canonical_name in card_limits:
            max_allowed = card_limits[card.canonical_name]
            if card.quantity > max_allowed:
                errors.append(ValidationError(
                    code="CARD_LIMIT_EXCEEDED",
                    card_name=card.canonical_name,
                    message=f"'{card.canonical_name}' tiene {card.quantity} copias, el máximo especial es {max_allowed}",
                    severity="error",
                    details={"actual": card.quantity, "maximum": max_allowed},
                ))
            return errors

        # Si es singleton y permite múltiples, el max_copies es 1 para no básicas
        if not allow_multiple:
            if card.quantity > 1:
                errors.append(ValidationError(
                    code="SINGLETON_VIOLATION",
                    card_name=card.canonical_name,
                    message=f"'{card.canonical_name}' tiene {card.quantity} copias, pero el formato singleton permite solo 1",
                    severity="error",
                    details={"actual": card.quantity, "maximum": 1},
                ))
        else:
            # Formato normal con max_copies
            if card.quantity > fmt.max_copies:
                errors.append(ValidationError(
                    code="TOO_MANY_COPIES",
                    card_name=card.canonical_name,
                    message=f"'{card.canonical_name}' tiene {card.quantity} copias, el máximo es {fmt.max_copies}",
                    severity="error",
                    details={"actual": card.quantity, "maximum": fmt.max_copies},
                ))

        return errors

    def _validate_color_identity(
        self,
        cards: list[DeckCard],
        commander: DeckCard | None,
        constraints: dict,
    ) -> list[ValidationError]:
        """Validar que las cartas estén dentro de la identidad de color del commander."""
        errors = []

        if commander is None:
            return errors

        commander_identity = set(commander.color_identity or [])

        for card in cards:
            # Saltar el commander mismo
            if card.canonical_name == commander.canonical_name:
                continue

            card_identity = set(card.color_identity or [])

            # Identidad vacía (incoloro) siempre permitida
            if not card_identity:
                continue

            # Verificar que la identidad de la carta sea subconjunto del commander
            if not card_identity.issubset(commander_identity):
                outside_colors = card_identity - commander_identity
                errors.append(ValidationError(
                    code="COLOR_IDENTITY_VIOLATION",
                    card_name=card.canonical_name,
                    message=f"'{card.canonical_name}' tiene identidad de color {self._format_colors(card_identity)} "
                            f"que no está permitida con commander de identidad {self._format_colors(commander_identity)}",
                    severity="error",
                    details={
                        "card_identity": sorted(card_identity),
                        "commander_identity": sorted(commander_identity),
                        "outside_colors": sorted(outside_colors),
                    },
                ))

        return errors

    def _validate_commander(
        self, commander: DeckCard | None, fmt
    ) -> list[ValidationError]:
        """Validar requisitos del commander."""
        errors = []
        format_name = fmt._gf_name

        if commander is None:
            errors.append(ValidationError(
                code="MISSING_COMMANDER",
                message=f"{format_name} requiere un commander",
                severity="error",
            ))
            return errors

        # Verificar que sea Legendary Creature (si tenemos type_line)
        if commander.type_line:
            is_legendary = "Legendary" in commander.type_line
            is_creature = "Creature" in commander.type_line

            if not is_legendary or not is_creature:
                errors.append(ValidationError(
                    code="INVALID_COMMANDER",
                    card_name=commander.canonical_name,
                    message=f"'{commander.canonical_name}' no es una criatura legendaria",
                    severity="error",
                    details={"type_line": commander.type_line},
                ))

        return errors

    def _validate_guardian_required(
        self,
        cards: list[DeckCard],
        constraints: dict,
    ) -> tuple[list[ValidationError], DeckCard | None]:
        """Validar que el mazo tenga exactamente 1 carta con el supertipo __REDACTADO_AUTH__.

        Returns:
            Tupla (errores, carta_guardián). Si no hay exactamente 1,
            el guardián es None.
        """
        errors: list[ValidationError] = []
        required_supertype = constraints["guardian_required"].get(
            "supertype", ""
        ).upper()

        guardian_candidates = [
            c for c in cards
            if c.supertype and c.supertype.upper() == required_supertype
        ]

        if len(guardian_candidates) == 0:
            errors.append(ValidationError(
                code="MISSING_GUARDIAN",
                message=f"El mazo debe contener exactamente 1 carta con supertipo '{required_supertype.lower()}'",
                severity="error",
            ))
            return errors, None

        if len(guardian_candidates) > 1:
            names = [c.canonical_name for c in guardian_candidates]
            errors.append(ValidationError(
                code="MULTIPLE_GUARDIANS",
                message=f"El mazo debe tener exactamente 1 carta con supertipo '{required_supertype.lower()}', "
                        f"pero tiene {len(guardian_candidates)}: {', '.join(names)}",
                severity="error",
                details={"guardians": names},
            ))
            return errors, None

        return errors, guardian_candidates[0]

    def _validate_single_tribe(
        self,
        cards: list[DeckCard],
        constraints: dict,
        guardian: DeckCard | None = None,
    ) -> list[ValidationError]:
        """Validar que todas las cartas compartan al menos una tribu (subtype).

        Si hay guardián, la tribu se determina por los subtypes del guardián
        (excluyendo el supertype). Si no hay guardián (Alianza), se requiere
        que todas las cartas compartan al menos un subtype en común.
        """
        errors: list[ValidationError] = []

        # Determinar subtypes de referencia
        if guardian is not None:
            guardian_supertype = constraints.get(
                "guardian_required", {}
            ).get("supertype", "").upper()
            reference_subtypes = {
                s.upper() for s in guardian.subtypes
            } - {guardian_supertype}
        else:
            # Alianza: intersección de todos los subtypes
            all_subtype_sets = [
                {s.upper() for s in c.subtypes}
                for c in cards if c.subtypes
            ]
            if not all_subtype_sets:
                return errors
            reference_subtypes = set.intersection(*all_subtype_sets)
            if not reference_subtypes:
                # No hay tribu común, todas fallan
                for card in cards:
                    if card.subtypes:
                        errors.append(ValidationError(
                            code="TRIBE_MISMATCH",
                            card_name=card.canonical_name,
                            message=f"'{card.canonical_name}' no comparte tribu con el resto del mazo",
                            severity="error",
                        ))
                return errors

        for card in cards:
            # Saltar al guardián mismo
            if guardian and card.canonical_name == guardian.canonical_name:
                continue
            # Cartas sin subtypes siempre permitidas
            if not card.subtypes:
                continue
            card_subtypes = {s.upper() for s in card.subtypes}
            if not card_subtypes & reference_subtypes:
                errors.append(ValidationError(
                    code="TRIBE_MISMATCH",
                    card_name=card.canonical_name,
                    message=f"'{card.canonical_name}' no comparte tribu con el mazo",
                    severity="error",
                ))

        return errors

    def _validate_rarity_restriction(
        self,
        cards: list[DeckCard],
        constraints: dict,
    ) -> list[ValidationError]:
        """Validar que todas las cartas tengan rareza permitida."""
        errors: list[ValidationError] = []
        allowed = {
            r.lower()
            for r in constraints["rarity_restriction"].get(
                "allowed_rarities", []
            )
        }

        for card in cards:
            # Sin rareza = backward compat (MTG no envía rarity)
            if card.rarity is None:
                continue
            if card.rarity.lower() not in allowed:
                errors.append(ValidationError(
                    code="RARITY_NOT_ALLOWED",
                    card_name=card.canonical_name,
                    message=f"'{card.canonical_name}' tiene rareza '{card.rarity}' que no está permitida en este formato",
                    severity="error",
                    details={
                        "rarity": card.rarity,
                        "allowed": sorted(allowed),
                    },
                ))

        return errors

    def _find_commander(
        self,
        cards: list[DeckCard],
        commander_name: str | None,
    ) -> DeckCard | None:
        """Encontrar el commander en la lista de cartas."""
        # Primero buscar por is_commander=True
        for card in cards:
            if card.is_commander:
                return card

        # Si no, buscar por nombre
        if commander_name:
            for card in cards:
                if card.canonical_name == commander_name:
                    return card

        return None

    def _format_colors(self, colors: set[str]) -> str:
        """Formatear conjunto de colores en orden WUBRG."""
        wubrg = ["W", "U", "B", "R", "G"]
        sorted_colors = [c for c in wubrg if c in colors]
        if not sorted_colors:
            return "incoloro"
        return "{" + "}{".join(sorted_colors) + "}"


__all__ = ["MTGRuleValidator", "BASIC_LANDS", "is_basic_land"]
