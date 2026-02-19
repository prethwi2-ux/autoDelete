"""
Lightweight TTL in-memory cache for hot-path bot data.
Avoids DB round-trips on every message in high-traffic groups.
"""
import asyncio
import time
from typing import Any

_store: dict[str, tuple[Any, float]] = {}
_lock = asyncio.Lock()


def _make_key(*parts) -> str:
    return ":".join(str(p) for p in parts)


async def cache_get(key: str) -> Any | None:
    async with _lock:
        entry = _store.get(key)
        if not entry:
            return None
        value, expires_at = entry
        if time.monotonic() > expires_at:
            del _store[key]
            return None
        return value


async def cache_set(key: str, value: Any, ttl: int = 60) -> None:
    async with _lock:
        _store[key] = (value, time.monotonic() + ttl)


async def cache_delete(key: str) -> None:
    async with _lock:
        _store.pop(key, None)


async def cache_clear_prefix(prefix: str) -> None:
    async with _lock:
        keys = [k for k in _store if k.startswith(prefix)]
        for k in keys:
            del _store[k]


# ── Convenience wrappers ─────────────────────────────────────────────────────

def autodelete_key(chat_id: int) -> str:
    return _make_key("ad", chat_id)


def ban_key(user_id: int) -> str:
    return _make_key("ban", user_id)


async def get_cached_autodelete(chat_id: int) -> dict | None:
    """Return cached autodelete config or None if not cached."""
    return await cache_get(autodelete_key(chat_id))


async def set_cached_autodelete(chat_id: int, cfg: dict, ttl: int = 60) -> None:
    await cache_set(autodelete_key(chat_id), cfg, ttl=ttl)


async def invalidate_autodelete(chat_id: int) -> None:
    await cache_delete(autodelete_key(chat_id))


async def get_cached_ban(user_id: int) -> bool | None:
    """Return cached ban status or None if not cached."""
    return await cache_get(ban_key(user_id))


async def set_cached_ban(user_id: int, banned: bool, ttl: int = 120) -> None:
    await cache_set(ban_key(user_id), banned, ttl=ttl)


async def invalidate_ban(user_id: int) -> None:
    await cache_delete(ban_key(user_id))
