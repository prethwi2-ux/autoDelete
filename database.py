import aiosqlite
import asyncio
import datetime
from config import DB_PATH
import os

os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

# Shared connection pool: one persistent connection per coroutine domain.
# WAL mode allows concurrent reads without blocking writes.
_DB_PRAGMAS = """
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=NORMAL;
    PRAGMA cache_size=-32000;
    PRAGMA temp_store=MEMORY;
    PRAGMA mmap_size=268435456;
"""


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        # Apply performance pragmas
        await db.executescript(_DB_PRAGMAS)
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id     INTEGER PRIMARY KEY,
                username    TEXT,
                full_name   TEXT,
                joined_at   TEXT DEFAULT (datetime('now')),
                is_banned   INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS groups (
                chat_id     INTEGER PRIMARY KEY,
                title       TEXT,
                chat_type   TEXT,
                joined_at   TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS autodelete_settings (
                chat_id         INTEGER PRIMARY KEY,
                enabled         INTEGER DEFAULT 0,
                delay_seconds   INTEGER DEFAULT 60,
                delete_count    INTEGER DEFAULT 0,
                whitelist_users TEXT DEFAULT '',
                whitelist_cmds  TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS broadcast_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                sent_at     TEXT DEFAULT (datetime('now')),
                bc_type     TEXT,
                target      TEXT,
                success     INTEGER DEFAULT 0,
                failed      INTEGER DEFAULT 0,
                blocked     INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS gbanned_users (
                user_id     INTEGER PRIMARY KEY,
                reason      TEXT DEFAULT 'No reason provided',
                banned_at   TEXT DEFAULT (datetime('now')),
                banned_by   INTEGER
            );

            CREATE TABLE IF NOT EXISTS bot_settings (
                key         TEXT PRIMARY KEY,
                value       TEXT NOT NULL
            );

            -- Hidden/whitelisted bot admins per chat
            -- chat_id = 0 means global (any chat)
            CREATE TABLE IF NOT EXISTS bot_admins (
                chat_id     INTEGER NOT NULL,
                user_id     INTEGER NOT NULL,
                added_at    TEXT DEFAULT (datetime('now')),
                PRIMARY KEY (chat_id, user_id)
            );

            -- Indexes for fast lookups at scale
            CREATE INDEX IF NOT EXISTS idx_users_banned ON users(is_banned);
            CREATE INDEX IF NOT EXISTS idx_users_joined ON users(joined_at);
            CREATE INDEX IF NOT EXISTS idx_groups_type ON groups(chat_type);
            CREATE INDEX IF NOT EXISTS idx_autodelete_enabled ON autodelete_settings(enabled);
            CREATE INDEX IF NOT EXISTS idx_broadcast_log_id ON broadcast_log(id DESC);
            CREATE INDEX IF NOT EXISTS idx_gbanned_at ON gbanned_users(banned_at);
            CREATE INDEX IF NOT EXISTS idx_bot_admins_user ON bot_admins(user_id);
        """)
        await db.commit()


# ── Users ──────────────────────────────────────────────────────────────────────

async def add_user(user_id: int, username: str | None, full_name: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, username, full_name) VALUES (?,?,?)",
            (user_id, username, full_name),
        )
        await db.commit()


async def get_user(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
            return row


async def ban_user(user_id: int, ban: bool = True):
    from utils.cache import invalidate_ban
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET is_banned=? WHERE user_id=?", (int(ban), user_id))
        await db.commit()
    await invalidate_ban(user_id)


async def is_banned(user_id: int) -> bool:
    from utils.cache import get_cached_ban, set_cached_ban
    cached = await get_cached_ban(user_id)
    if cached is not None:
        return cached
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT is_banned FROM users WHERE user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
            result = bool(row and row[0])
    await set_cached_ban(user_id, result)
    return result


async def get_all_user_ids() -> list[int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users WHERE is_banned=0") as cur:
            rows = await cur.fetchall()
            return [r[0] for r in rows]


async def get_all_group_ids() -> list[int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT chat_id FROM groups") as cur:
            rows = await cur.fetchall()
            return [r[0] for r in rows]


async def get_all_groups_info() -> list[tuple]:
    """Return (chat_id, title, chat_type) for all registered groups/channels."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT chat_id, title, chat_type FROM groups ORDER BY title") as cur:
            return await cur.fetchall()


# ── Groups ──────────────────────────────────────────────────────────────────────

async def add_group(chat_id: int, title: str, chat_type: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO groups (chat_id, title, chat_type) VALUES (?,?,?)",
            (chat_id, title, chat_type),
        )
        await db.commit()


async def remove_group(chat_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM groups WHERE chat_id=?", (chat_id,))
        await db.commit()


# ── Auto-delete settings ────────────────────────────────────────────────────────

async def set_autodelete(chat_id: int, enabled: bool, delay: int = 60):
    from utils.cache import invalidate_autodelete
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO autodelete_settings (chat_id, enabled, delay_seconds)
               VALUES (?,?,?)
               ON CONFLICT(chat_id) DO UPDATE SET enabled=excluded.enabled, delay_seconds=excluded.delay_seconds""",
            (chat_id, int(enabled), delay),
        )
        await db.commit()
    await invalidate_autodelete(chat_id)  # bust cache on write


async def get_autodelete(chat_id: int) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT enabled, delay_seconds, delete_count, whitelist_users, whitelist_cmds FROM autodelete_settings WHERE chat_id=?",
            (chat_id,),
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return {"enabled": False, "delay": 60, "count": 0, "wl_users": [], "wl_cmds": []}
            return {
                "enabled": bool(row[0]),
                "delay": row[1],
                "count": row[2],
                "wl_users": [int(x) for x in row[3].split(",") if x],
                "wl_cmds": [x for x in row[4].split(",") if x],
            }


async def increment_delete_count(chat_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE autodelete_settings SET delete_count=delete_count+1 WHERE chat_id=?", (chat_id,)
        )
        await db.commit()


async def update_whitelist(chat_id: int, wl_users: list[int], wl_cmds: list[str]):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE autodelete_settings SET whitelist_users=?, whitelist_cmds=? WHERE chat_id=?",
            (",".join(str(u) for u in wl_users), ",".join(wl_cmds), chat_id),
        )
        await db.commit()


# ── Broadcast log ───────────────────────────────────────────────────────────────

async def log_broadcast(bc_type: str, target: str, success: int, failed: int, blocked: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO broadcast_log (bc_type, target, success, failed, blocked) VALUES (?,?,?,?,?)",
            (bc_type, target, success, failed, blocked),
        )
        await db.commit()


async def get_broadcast_logs(limit: int = 10) -> list:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT sent_at, bc_type, target, success, failed, blocked FROM broadcast_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ) as cur:
            return await cur.fetchall()


# ── Stats ───────────────────────────────────────────────────────────────────────

async def get_stats() -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM users") as cur:
            total_users = (await cur.fetchone())[0]
        async with db.execute(
            "SELECT COUNT(*) FROM users WHERE joined_at >= datetime('now','-1 day')"
        ) as cur:
            new_today = (await cur.fetchone())[0]
        async with db.execute(
            "SELECT COUNT(*) FROM users WHERE joined_at >= datetime('now','-7 days')"
        ) as cur:
            new_week = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM groups") as cur:
            total_groups = (await cur.fetchone())[0]
        async with db.execute("SELECT SUM(delete_count) FROM autodelete_settings") as cur:
            deleted = (await cur.fetchone())[0] or 0
        async with db.execute(
            "SELECT sent_at, bc_type, target, success, failed FROM broadcast_log ORDER BY id DESC LIMIT 1"
        ) as cur:
            last_bc = await cur.fetchone()
        return {
            "total_users": total_users,
            "new_today": new_today,
            "new_week": new_week,
            "total_groups": total_groups,
            "deleted": deleted,
            "last_bc": last_bc,
        }

# ── Global Ban ─────────────────────────────────────────────────────────────────

async def gban_user(user_id: int, reason: str = "No reason provided", banned_by: int = 0):
    """Add user to global ban list and mark as banned in users table."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO gbanned_users (user_id, reason, banned_by) VALUES (?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET reason=excluded.reason, banned_by=excluded.banned_by,
               banned_at=datetime('now')""",
            (user_id, reason, banned_by),
        )
        # Also ensure user exists and is marked banned
        await db.execute(
            "INSERT INTO users (user_id, username, full_name, is_banned) VALUES (?,?,?,1)"
            " ON CONFLICT(user_id) DO UPDATE SET is_banned=1",
            (user_id, None, f"GBanned#{user_id}"),
        )
        await db.commit()


async def gunban_user(user_id: int):
    """Remove user from global ban list and unban in users table."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM gbanned_users WHERE user_id=?", (user_id,))
        await db.execute("UPDATE users SET is_banned=0 WHERE user_id=?", (user_id,))
        await db.commit()


async def is_gbanned(user_id: int) -> tuple[bool, str]:
    """Returns (True, reason) if user is gbanned, else (False, '')."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT reason FROM gbanned_users WHERE user_id=?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
            return (True, row[0]) if row else (False, "")


async def get_gban_list(limit: int = 10, offset: int = 0) -> list:
    """Return paginated list of gbanned users."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT user_id, reason, banned_at FROM gbanned_users ORDER BY banned_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ) as cur:
            return await cur.fetchall()


async def get_gban_count() -> int:
    """Return total number of gbanned users."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM gbanned_users") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


# ── Bot settings ───────────────────────────────────────────────────────────────

async def get_setting(key: str, default: str = "") -> str:
    """Retrieve a persisted bot setting by key."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM bot_settings WHERE key=?", (key,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else default


async def set_setting(key: str, value: str) -> None:
    """Persist a bot setting (upsert)."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO bot_settings (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        await db.commit()


# ── Bot admins (hidden / whitelisted) ──────────────────────────────────────────

async def add_bot_admin(chat_id: int, user_id: int) -> None:
    """Whitelist a user as a bot admin for a specific chat (or globally if chat_id=0)."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO bot_admins (chat_id, user_id) VALUES (?,?)",
            (chat_id, user_id),
        )
        await db.commit()


async def remove_bot_admin(chat_id: int, user_id: int) -> bool:
    """Remove a bot admin entry. Returns True if a row was deleted."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "DELETE FROM bot_admins WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        await db.commit()
        return cur.rowcount > 0


async def list_bot_admins(chat_id: int) -> list[int]:
    """Return user_ids that are bot admins for the given chat OR globally (chat_id=0)."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT user_id FROM bot_admins WHERE chat_id=? OR chat_id=0",
            (chat_id,),
        ) as cur:
            rows = await cur.fetchall()
            return [r[0] for r in rows]


async def is_bot_admin(chat_id: int, user_id: int) -> bool:
    """True if user_id is a whitelisted bot admin for chat_id or globally."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT 1 FROM bot_admins WHERE (chat_id=? OR chat_id=0) AND user_id=? LIMIT 1",
            (chat_id, user_id),
        ) as cur:
            return await cur.fetchone() is not None
