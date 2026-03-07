"""Sincronización de datos desde fuentes externas (Scryfall)."""

import logging
from datetime import date, datetime, timezone
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from rules_service.config import get_settings
from rules_service.db.models import RuleBannedCard, RuleFormat, RuleGame
from rules_service.db.repository import RulesRepository

logger = logging.getLogger(__name__)


class ScryfallBanSync:
    """Sincroniza bans desde Scryfall API."""

    BANS_ENDPOINT = "/bans"

    def __init__(self, session: AsyncSession) -> None:
        """Inicializar sync service.

        Args:
            session: Sesión de base de datos
        """
        self.session = session
        self.repo = RulesRepository(session)
        settings = get_settings()
        self.base_url = settings.scryfall_api_url.rstrip("/")
        self.timeout = settings.http_timeout

    async def sync_bans(self, game_code: str = "mtg") -> dict:
        """Sincronizar bans desde Scryfall para un juego.

        Args:
            game_code: Código del juego (default: "mtg")

        Returns:
            Dict con estadísticas de sync: {format: {added, removed, unchanged}}
        """
        if game_code.lower() != "mtg":
            logger.warning(f"Sync no implementado para juego: {game_code}")
            return {"error": f"Sync not implemented for game: {game_code}"}

        # Obtener juego
        game = await self.repo.get_game_by_code(game_code)
        if not game:
            return {"error": f"Game not found: {game_code}"}

        # Fetch bans from Scryfall
        try:
            bans_data = await self._fetch_scryfall_bans()
        except Exception as e:
            logger.error(f"Error fetching Scryfall bans: {e}")
            return {"error": str(e)}

        stats = {}

        # Process each format's bans
        for format_code, banned_cards in bans_data.items():
            format_stats = await self._sync_format_bans(game.code, format_code, banned_cards)
            stats[format_code] = format_stats

        return stats

    BANS_ENDPOINT = "/cards/search"

    async def _fetch_scryfall_bans(self) -> dict[str, list[dict]]:
        """Obtener bans desde Scryfall API usando búsqueda.

        Returns:
            Dict {format_code: [{name, reason, announced_date, effective_date}, ...]}
        """
        bans_by_format: dict[str, list[dict]] = {}

        # Formatos MTG soportados
        formats = ["standard", "modern", "legacy", "vintage", "commander", "pioneer", "pauper"]

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for fmt in formats:
                try:
                    # Scryfall usa query banned:<format> para buscar cartas baneadas
                    url = f"{self.base_url}{self.BANS_ENDPOINT}?q=banned:{fmt}"
                    logger.info(f"Fetching banned cards for {fmt} from Scryfall")

                    response = await client.get(url)
                    if response.status_code == 404:
                        # No hay cartas baneadas para este formato
                        bans_by_format[fmt] = []
                        continue

                    response.raise_for_status()
                    data = response.json()

                    banned_cards = []
                    for card in data.get("data", []):
                        banned_cards.append({
                            "name": card.get("name"),
                            "reason": None,  # Scryfall no provee razón
                            "announced_date": None,  # Scryfall no provee fecha
                            "effective_date": None,
                        })

                    bans_by_format[fmt] = banned_cards
                    logger.info(f"Found {len(banned_cards)} banned cards for {fmt}")

                    # Respetar rate limit de Scryfall (100ms entre requests)
                    import asyncio
                    await asyncio.sleep(0.1)

                except Exception as e:
                    logger.warning(f"Error fetching bans for {fmt}: {e}")
                    bans_by_format[fmt] = []

        logger.info(f"Fetched bans for {len(bans_by_format)} formats from Scryfall")
        return bans_by_format

    def _parse_date(self, date_str: str | None) -> date | None:
        """Parse date string from Scryfall.

        Args:
            date_str: Date string in various formats

        Returns:
            date object or None
        """
        if not date_str:
            return None

        # Try ISO format first (YYYY-MM-DD)
        try:
            return datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            pass

        # Try other common formats
        for fmt in ["%Y/%m/%d", "%m/%d/%Y", "%d-%m-%Y"]:
            try:
                return datetime.strptime(date_str, fmt).date()
            except ValueError:
                continue

        return None

    async def _sync_format_bans(
        self,
        game_code: str,
        format_code: str,
        banned_cards: list[dict],
    ) -> dict:
        """Sincronizar bans para un formato específico.

        Args:
            game_code: Código del juego (ej: 'mtg')
            format_code: Código del formato
            banned_cards: Lista de cartas baneadas desde Scryfall

        Returns:
            Dict con {added, removed, unchanged, errors}
        """
        # Obtener formato
        fmt = await self.repo.get_format_by_code(game_code, format_code)
        if not fmt:
            logger.warning(f"Formato no encontrado: {format_code}")
            return {"added": 0, "removed": 0, "unchanged": 0, "errors": 0, "skipped": True}

        stats = {"added": 0, "removed": 0, "unchanged": 0, "errors": 0}

        # Obtener bans actuales de la DB
        current_bans = await self.repo.get_banned_cards(fmt.id)
        current_ban_names = {b.canonical_name: b for b in current_bans}

        # Nombres de cartas baneadas desde Scryfall
        new_ban_names = {b["name"] for b in banned_cards}

        # Agregar nuevos bans
        for card_data in banned_cards:
            card_name = card_data["name"]
            if card_name not in current_ban_names:
                try:
                    await self._add_ban(
                        format_id=fmt.id,
                        canonical_name=card_name,
                        reason=card_data.get("reason"),
                        announced_date=card_data.get("announced_date"),
                        effective_date=card_data.get("effective_date"),
                    )
                    stats["added"] += 1
                except Exception as e:
                    logger.error(f"Error adding ban for {card_name}: {e}")
                    stats["errors"] += 1
            else:
                stats["unchanged"] += 1

        # Remover bans que ya no están en Scryfall
        for existing_name in current_ban_names:
            if existing_name not in new_ban_names:
                try:
                    await self._remove_ban(fmt.id, existing_name)
                    stats["removed"] += 1
                except Exception as e:
                    logger.error(f"Error removing ban for {existing_name}: {e}")
                    stats["errors"] += 1

        await self.session.commit()
        logger.info(
            f"Sync completado para {format_code}: "
            f"added={stats['added']}, removed={stats['removed']}, "
            f"unchanged={stats['unchanged']}, errors={stats['errors']}"
        )

        return stats

    async def _add_ban(
        self,
        format_id: UUID,
        canonical_name: str,
        reason: str | None = None,
        announced_date: date | None = None,
        effective_date: date | None = None,
    ) -> RuleBannedCard:
        """Agregar una carta prohibida.

        Args:
            format_id: UUID del formato
            canonical_name: Nombre canónico de la carta
            reason: Razón del ban
            announced_date: Fecha de anuncio
            effective_date: Fecha de efectividad

        Returns:
            RuleBannedCard creado
        """
        ban = RuleBannedCard(
            format_id=format_id,
            canonical_name=canonical_name,
            ban_type="banned",
            reason=reason,
            announced_date=announced_date or date.today(),
            effective_date=effective_date,
        )
        self.session.add(ban)
        return ban

    async def _remove_ban(self, format_id: UUID, canonical_name: str) -> bool:
        """Remover una carta prohibida.

        Args:
            format_id: UUID del formato
            canonical_name: Nombre canónico de la carta

        Returns:
            True si se removió, False si no existía
        """
        existing = await self.repo.is_card_banned(format_id, canonical_name)
        if existing:
            await self.session.delete(existing)
            return True
        return False


__all__ = ["ScryfallBanSync"]
