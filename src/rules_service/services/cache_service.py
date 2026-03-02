"""Servicio de cache Redis para Rule Engine."""

import json
import logging
from typing import Any

import redis.asyncio as redis

from rules_service.config import get_settings

logger = logging.getLogger(__name__)


class RulesCache:
    """Cache Redis para listas de bans y formatos."""

    def __init__(self) -> None:
        """Inicializar cache."""
        settings = get_settings()
        self._redis_url = settings.redis_url
        self._ttl = settings.cache_ttl_seconds
        self._enabled = settings.cache_enabled
        self._client: redis.Redis | None = None

    async def _get_client(self) -> redis.Redis | None:
        """Obtener cliente Redis (lazy init)."""
        if not self._enabled:
            return None

        if self._client is None:
            try:
                self._client = redis.from_url(
                    self._redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                )
                # Test connection
                await self._client.ping()
                logger.info("Redis cache connected")
            except Exception as e:
                logger.warning(f"Redis connection failed, caching disabled: {e}")
                self._enabled = False
                return None

        return self._client

    async def close(self) -> None:
        """Cerrar conexión Redis."""
        if self._client:
            await self._client.close()
            self._client = None

    async def get(self, key: str) -> Any | None:
        """Obtener valor del cache.

        Args:
            key: Clave del cache

        Returns:
            Valor deserializado o None si no existe
        """
        client = await self._get_client()
        if client is None:
            return None

        try:
            value = await client.get(key)
            if value is None:
                return None
            return json.loads(value)
        except Exception as e:
            logger.warning(f"Cache get error for key '{key}': {e}")
            return None

    async def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """Guardar valor en cache.

        Args:
            key: Clave del cache
            value: Valor a guardar (debe ser serializable JSON)
            ttl: TTL en segundos (usa default si no se especifica)

        Returns:
            True si se guardó, False si falló
        """
        client = await self._get_client()
        if client is None:
            return False

        try:
            serialized = json.dumps(value)
            await client.set(key, serialized, ex=ttl or self._ttl)
            return True
        except Exception as e:
            logger.warning(f"Cache set error for key '{key}': {e}")
            return False

    async def delete(self, key: str) -> bool:
        """Eliminar valor del cache.

        Args:
            key: Clave del cache

        Returns:
            True si se eliminó, False si falló
        """
        client = await self._get_client()
        if client is None:
            return False

        try:
            await client.delete(key)
            return True
        except Exception as e:
            logger.warning(f"Cache delete error for key '{key}': {e}")
            return False

    async def delete_pattern(self, pattern: str) -> int:
        """Eliminar todas las claves que coinciden con un patrón.

        Args:
            pattern: Patrón de claves (ej: "bans:*")

        Returns:
            Número de claves eliminadas
        """
        client = await self._get_client()
        if client is None:
            return 0

        try:
            keys = []
            async for key in client.scan_iter(match=pattern):
                keys.append(key)

            if keys:
                await client.delete(*keys)
                return len(keys)
            return 0
        except Exception as e:
            logger.warning(f"Cache delete_pattern error for '{pattern}': {e}")
            return 0

    # === Métodos específicos para Rules ===

    def _bans_key(self, game_code: str, format_code: str) -> str:
        """Generar clave de cache para bans de un formato."""
        return f"bans:{game_code}:{format_code}"

    async def get_banned_cards(self, game_code: str, format_code: str) -> list | None:
        """Obtener lista de bans cacheada.

        Args:
            game_code: Código del juego
            format_code: Código del formato

        Returns:
            Lista de bans o None si no está en cache
        """
        key = self._bans_key(game_code, format_code)
        return await self.get(key)

    async def set_banned_cards(
        self, game_code: str, format_code: str, bans: list
    ) -> bool:
        """Guardar lista de bans en cache.

        Args:
            game_code: Código del juego
            format_code: Código del formato
            bans: Lista de bans a cachear

        Returns:
            True si se guardó, False si falló
        """
        key = self._bans_key(game_code, format_code)
        return await self.set(key, bans)

    async def invalidate_bans(self, game_code: str, format_code: str | None = None) -> int:
        """Invalidar cache de bans.

        Args:
            game_code: Código del juego
            format_code: Código del formato (si None, invalida todos los formatos)

        Returns:
            Número de claves eliminadas
        """
        if format_code:
            key = self._bans_key(game_code, format_code)
            deleted = await self.delete(key)
            return 1 if deleted else 0
        else:
            pattern = f"bans:{game_code}:*"
            return await self.delete_pattern(pattern)


# Singleton para uso global
_cache: RulesCache | None = None


def get_cache() -> RulesCache:
    """Obtener instancia del cache."""
    global _cache
    if _cache is None:
        _cache = RulesCache()
    return _cache


async def close_cache() -> None:
    """Cerrar conexión del cache."""
    global _cache
    if _cache:
        await _cache.close()
        _cache = None


__all__ = ["RulesCache", "get_cache", "close_cache"]
