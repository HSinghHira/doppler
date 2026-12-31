import asyncio
import aiosqlite
import os

from dopplerbot import instances

SAVEDATA_DIR = instances.savedata_dir()
SAVEDATA_DIR.mkdir(parents=True, exist_ok=True)

# One shared connection per bot (opening new connections for every request is expensive and doesn't make sense).
# A bot process only ever opens its own; the dashboard opens one for each bot it is asked about.
_dbs: dict[str, aiosqlite.Connection] = {}

# Locks the database until the query is completed. This ensures sequential access, which prevents "database is locked" errors.
_db_lock = asyncio.Lock()


async def _connect(bot_id: str = instances.CURRENT_BOT_ID) -> aiosqlite.Connection:
    db = _dbs.get(bot_id)
    if db is None:
        directory = instances.savedata_dir(bot_id)
        directory.mkdir(parents=True, exist_ok=True)
        db = await aiosqlite.connect(directory / "bot.db")
        await ensure_tables(db)
        _dbs[bot_id] = db
    return db


async def close_db(bot_id: str = instances.CURRENT_BOT_ID):
    async with _db_lock:
        db = _dbs.pop(bot_id, None)
        if db is not None:
            await db.close()


# FORCE TABLE CREATION
async def ensure_tables(db):
    # Settings are keyed by (category, key), where category doubles as the
    # plugin's namespace — a plugin declaring a common key like "channel_id"
    # must not collide with another plugin doing the same.
    await db.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            category TEXT NOT NULL DEFAULT 'Main',
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (category, key)
        )
    """)

    # The same for each server besides the main one, whose values are in the
    # table above. See dopplerbot/servers.py.
    await db.execute("""
        CREATE TABLE IF NOT EXISTS guild_settings (
            guild_id TEXT NOT NULL,
            category TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (guild_id, category, key)
        )
    """)

    await db.commit()


# First-run seeding, not a migration: `make start` writes a generated Lavalink
# password into .env, and this is how it reaches the music plugin's settings.
# Without it music would not work on a fresh install. Each entry is
# (env var, plugin_id, key); an unset variable is skipped, and a value already
# set from the dashboard is never overwritten.
ENV_SEEDS = [
    ("LAVALINK_PASSWORD", "music", "lavalink_password"),
    ("LAVALINK_URI", "music", "lavalink_uri"),
    ("YOUTUBE_OAUTH_REFRESH_TOKEN", "music", "youtube_oauth_refresh_token"),
]


async def seed_settings_from_env(db):
    for env_var, plugin_id, key in ENV_SEEDS:
        value = os.getenv(env_var)
        if not value:
            continue
        # Fill in a value that is missing *or* still blank: a placeholder row
        # created by a default should not shadow a real key sitting in .env.
        await db.execute(
            """
            INSERT INTO settings (category, key, value)
            VALUES (?, ?, ?)
            ON CONFLICT(category, key) DO UPDATE SET
                value = excluded.value
            WHERE settings.value = ''
            """,
            (plugin_id, key, value),
        )
    await db.commit()


# INIT DB
async def init_db():
    async with _db_lock:
        db = await _connect()
        await seed_settings_from_env(db)


# ---> SETTINGS
# GETTING SETTINGS
# category is optional for backwards compatibility: without it the first match
# for the key is returned regardless of namespace, which is only safe for the
# handful of globally-unique core keys (prefix, home_guild_id, module toggles).
# bot_id is for the dashboard, which serves every bot; a bot process leaves it out.
async def get_settings(
    key: str,
    default: str | None = None,
    category: str | None = None,
    bot_id: str = instances.CURRENT_BOT_ID,
) -> str | None:
    if category is None:
        query, params = "SELECT value FROM settings WHERE key = ? LIMIT 1", (key,)
    else:
        query, params = "SELECT value FROM settings WHERE category = ? AND key = ?", (category, key)

    async with _db_lock:
        db = await _connect(bot_id)
        async with db.execute(query, params) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else default


# GETTING CATEGORY SETTINGS
async def get_settings_by_category(
    category: str = "Main", bot_id: str = instances.CURRENT_BOT_ID
) -> dict[str, str]:
    async with _db_lock:
        db = await _connect(bot_id)
        async with db.execute(
            "SELECT key, value FROM settings WHERE category = ?",
            (category,),
        ) as cursor:
            rows = await cursor.fetchall()
            return {row[0]: row[1] for row in rows}


# SAVES CHANGES TO THE SETTINGS
async def set_settings(
    key: str, value: str, category: str = "Main", bot_id: str = instances.CURRENT_BOT_ID
):
    async with _db_lock:
        db = await _connect(bot_id)
        await db.execute(
            """
            INSERT INTO settings (category, key, value)
            VALUES (?, ?, ?)
            ON CONFLICT(category, key) DO UPDATE SET
                value = excluded.value
            """,
            (category, key, value),
        )
        await db.commit()


# ---> SETTINGS OF ONE SERVER
# For every server besides the main one. Ids are stored as text, like every
# other id in the settings.
async def get_guild_settings(guild_id: int, category: str) -> dict[str, str]:
    async with _db_lock:
        db = await _connect()
        async with db.execute(
            "SELECT key, value FROM guild_settings WHERE guild_id = ? AND category = ?",
            (str(guild_id), category),
        ) as cursor:
            return {key: value for key, value in await cursor.fetchall()}


async def get_guild_category(category: str) -> list[tuple[str, str, str]]:
    """One category across all servers, as (guild_id, key, value)."""
    async with _db_lock:
        db = await _connect()
        async with db.execute(
            "SELECT guild_id, key, value FROM guild_settings WHERE category = ?", (category,)
        ) as cursor:
            return [tuple(row) for row in await cursor.fetchall()]


async def set_guild_setting(guild_id: int, key: str, value: str, category: str):
    async with _db_lock:
        db = await _connect()
        await db.execute(
            """
            INSERT INTO guild_settings (guild_id, category, key, value)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, category, key) DO UPDATE SET
                value = excluded.value
            """,
            (str(guild_id), category, key, value),
        )
        await db.commit()
