"""Tests para RulesCache — servicio de cache Redis."""

from unittest.mock import AsyncMock, MagicMock, patch

from rules_service.services.cache_service import RulesCache

# === Helpers ===


def make_redis_client(ping_ok=True):
    """Mock de cliente Redis."""
    client = AsyncMock()
    if ping_ok:
        client.ping = AsyncMock(return_value=True)
    else:
        client.ping = AsyncMock(side_effect=ConnectionError("Redis no disponible"))
    return client


def make_cache(enabled=True, ttl=3600, redis_url="redis://localhost:6379/0"):
    """Instanciar RulesCache con settings mockeados."""
    settings_mock = MagicMock()
    settings_mock.redis_url = redis_url
    settings_mock.cache_ttl_seconds = ttl
    settings_mock.cache_enabled = enabled

    with patch("rules_service.services.cache_service.get_settings", return_value=settings_mock):
        return RulesCache()


# === Cache deshabilitado ===


class TestCacheDisabled:
    """Cuando cache_enabled=False todas las operaciones son no-ops."""

    async def test_get_returns_none(self):
        cache = make_cache(enabled=False)
        result = await cache.get("any_key")
        assert result is None

    async def test_set_returns_false(self):
        cache = make_cache(enabled=False)
        result = await cache.set("any_key", {"data": 1})
        assert result is False

    async def test_delete_returns_false(self):
        cache = make_cache(enabled=False)
        result = await cache.delete("any_key")
        assert result is False

    async def test_delete_pattern_returns_zero(self):
        cache = make_cache(enabled=False)
        result = await cache.delete_pattern("bans:*")
        assert result == 0


# === Fallback cuando Redis no está disponible ===


class TestCacheConnectionFailure:
    """Cuando Redis falla al conectar, el cache se auto-deshabilita."""

    async def test_get_after_connection_failure_returns_none(self):
        cache = make_cache(enabled=True)
        failing_client = make_redis_client(ping_ok=False)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = failing_client
            result = await cache.get("some_key")

        assert result is None
        # El cache se deshabilita solo tras el fallo
        assert cache._enabled is False

    async def test_set_after_connection_failure_returns_false(self):
        cache = make_cache(enabled=True)
        failing_client = make_redis_client(ping_ok=False)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = failing_client
            result = await cache.set("some_key", "value")

        assert result is False


# === Operación GET ===


class TestCacheGet:
    """Tests para RulesCache.get()."""

    async def test_get_hit_returns_deserialized_value(self):
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.get = AsyncMock(return_value='["card1", "card2"]')

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.get("bans:mtg:standard")

        assert result == ["card1", "card2"]

    async def test_get_miss_returns_none(self):
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.get = AsyncMock(return_value=None)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.get("bans:mtg:standard")

        assert result is None

    async def test_get_redis_error_returns_none(self):
        """Error de Redis en get() devuelve None sin propagar excepción."""
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.get = AsyncMock(side_effect=Exception("Redis error"))

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.get("any_key")

        assert result is None


# === Operación SET ===


class TestCacheSet:
    """Tests para RulesCache.set()."""

    async def test_set_stores_serialized_value(self):
        cache = make_cache(ttl=1800)
        redis_client = make_redis_client()
        redis_client.set = AsyncMock(return_value=True)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.set("bans:mtg:modern", ["Black Lotus"])

        assert result is True
        redis_client.set.assert_called_once_with(
            "bans:mtg:modern", '["Black Lotus"]', ex=1800
        )

    async def test_set_with_custom_ttl(self):
        cache = make_cache(ttl=3600)
        redis_client = make_redis_client()
        redis_client.set = AsyncMock(return_value=True)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            await cache.set("key", "value", ttl=600)

        redis_client.set.assert_called_once_with("key", '"value"', ex=600)

    async def test_set_redis_error_returns_false(self):
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.set = AsyncMock(side_effect=Exception("Redis error"))

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.set("key", "value")

        assert result is False


# === Operación DELETE ===


class TestCacheDelete:
    """Tests para RulesCache.delete()."""

    async def test_delete_existing_key(self):
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.delete = AsyncMock(return_value=1)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.delete("bans:mtg:standard")

        assert result is True
        redis_client.delete.assert_called_once_with("bans:mtg:standard")

    async def test_delete_redis_error_returns_false(self):
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.delete = AsyncMock(side_effect=Exception("Redis error"))

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.delete("any_key")

        assert result is False


# === Operación DELETE_PATTERN ===


class TestCacheDeletePattern:
    """Tests para RulesCache.delete_pattern()."""

    async def test_delete_pattern_removes_matching_keys(self):
        cache = make_cache()
        redis_client = make_redis_client()

        keys = ["bans:mtg:standard", "bans:mtg:modern"]
        redis_client.scan_iter = AsyncMock()

        async def mock_scan_iter(match):
            for k in keys:
                yield k

        redis_client.scan_iter = mock_scan_iter
        redis_client.delete = AsyncMock(return_value=2)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            count = await cache.delete_pattern("bans:mtg:*")

        assert count == 2
        redis_client.delete.assert_called_once_with(*keys)

    async def test_delete_pattern_no_matches_returns_zero(self):
        cache = make_cache()
        redis_client = make_redis_client()

        async def mock_scan_iter(match):
            return
            yield  # hace la función generator

        redis_client.scan_iter = mock_scan_iter

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            count = await cache.delete_pattern("bans:unknown:*")

        assert count == 0


# === Métodos de dominio ===


class TestDomainMethods:
    """Tests para métodos específicos de bans."""

    async def test_get_banned_cards_hit(self):
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.get = AsyncMock(return_value='["Black Lotus", "Ancestral Recall"]')

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            result = await cache.get_banned_cards("mtg", "vintage")

        assert result == ["Black Lotus", "Ancestral Recall"]

    async def test_set_banned_cards_uses_correct_key(self):
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.set = AsyncMock(return_value=True)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            await cache.set_banned_cards("mtg", "standard", ["Lightning Bolt"])

        call_args = redis_client.set.call_args
        assert call_args[0][0] == "bans:mtg:standard"

    async def test_invalidate_bans_specific_format(self):
        """Invalidar un formato específico borra solo esa clave."""
        cache = make_cache()
        redis_client = make_redis_client()
        redis_client.delete = AsyncMock(return_value=1)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            count = await cache.invalidate_bans("mtg", "standard")

        assert count == 1
        redis_client.delete.assert_called_once_with("bans:mtg:standard")

    async def test_invalidate_bans_all_formats(self):
        """Invalidar sin format_code usa delete_pattern para limpiar todos."""
        cache = make_cache()
        redis_client = make_redis_client()

        deleted_keys = ["bans:mtg:standard", "bans:mtg:modern", "bans:mtg:legacy"]

        async def mock_scan_iter(match):
            for k in deleted_keys:
                yield k

        redis_client.scan_iter = mock_scan_iter
        redis_client.delete = AsyncMock(return_value=3)

        with patch("rules_service.services.cache_service.redis") as mock_redis:
            mock_redis.from_url.return_value = redis_client
            count = await cache.invalidate_bans("mtg")

        assert count == 3

    def test_bans_key_format(self):
        """La clave de cache sigue el patrón bans:{game}:{format}."""
        cache = make_cache()
        assert cache._bans_key("mtg", "commander") == "bans:mtg:commander"
        assert cache._bans_key("lairen", "standard") == "bans:lairen:standard"
