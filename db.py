"""
db.py – Database module (SQLite + aiosqlite)
Menyimpan konfigurasi grup, warning, dan ban record.
"""
import logging
import aiosqlite
from config import DB_PATH

logger = logging.getLogger(__name__)

_db: aiosqlite.Connection | None = None


async def get_db() -> aiosqlite.Connection:
    """Ambil koneksi DB (singleton). Auto-init tabel kalau belum ada."""
    global _db
    if _db is None:
        _db = await aiosqlite.connect(DB_PATH)
        _db.row_factory = aiosqlite.Row
        await _db.execute("PRAGMA journal_mode=WAL")
        await _create_tables(_db)
        logger.info(f"DB connected: {DB_PATH}")
    return _db


async def close_db():
    """Tutup koneksi DB (dipanggil saat shutdown)."""
    global _db
    if _db is not None:
        await _db.close()
        _db = None


async def _create_tables(db: aiosqlite.Connection):
    """Buat semua tabel yang dibutuhkan."""
    await db.execute("""
        CREATE TABLE IF NOT EXISTS groups (
            group_id INTEGER PRIMARY KEY,
            warn_limit INTEGER DEFAULT 3,
            enforce_username INTEGER DEFAULT 1,
            log_channel_id INTEGER DEFAULT 0,
            ai_enabled INTEGER DEFAULT 1,
            filter_spam INTEGER DEFAULT 1,
            filter_toxic INTEGER DEFAULT 1,
            filter_sara INTEGER DEFAULT 1,
            filter_promo INTEGER DEFAULT 1
        )
    """)
    # Migrate: tambah kolom baru kalau belum ada (untuk DB lama)
    for col, default in [
        ("filter_spam", 1), ("filter_toxic", 1),
        ("filter_sara", 1), ("filter_promo", 1),
    ]:
        try:
            await db.execute(f"ALTER TABLE groups ADD COLUMN {col} INTEGER DEFAULT {default}")
        except Exception:
            pass  # kolom sudah ada

    await db.execute("""
        CREATE TABLE IF NOT EXISTS warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            reason TEXT DEFAULT '',
            warned_by INTEGER NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    await db.execute("""
        CREATE TABLE IF NOT EXISTS banned_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            reason TEXT DEFAULT '',
            banned_by INTEGER NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    await db.execute("""
        CREATE TABLE IF NOT EXISTS username_warned (
            group_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            last_warned DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (group_id, user_id)
        )
    """)
    await db.execute("""
        CREATE INDEX IF NOT EXISTS idx_warnings_group_user
        ON warnings(group_id, user_id)
    """)
    await db.commit()
    logger.info("DB tables verified/created")


async def init_db():
    """Alias untuk backward compat."""
    await get_db()


# === Group config ===

async def get_group_config(group_id: int) -> dict:
    """Ambil konfigurasi grup, buat default jika belum ada."""
    db = await get_db()
    cursor = await db.execute(
        "SELECT * FROM groups WHERE group_id = ?", (group_id,)
    )
    row = await cursor.fetchone()
    if row is None:
        await db.execute(
            "INSERT INTO groups (group_id) VALUES (?)", (group_id,)
        )
        await db.commit()
        return {
            "group_id": group_id,
            "warn_limit": 3,
            "enforce_username": True,
            "log_channel_id": 0,
            "ai_enabled": True,
            "filter_spam": True,
            "filter_toxic": True,
            "filter_sara": True,
            "filter_promo": True,
        }
    return {
        "group_id": row["group_id"],
        "warn_limit": row["warn_limit"],
        "enforce_username": bool(row["enforce_username"]),
        "log_channel_id": row["log_channel_id"],
        "ai_enabled": bool(row["ai_enabled"]),
        "filter_spam": bool(row["filter_spam"]),
        "filter_toxic": bool(row["filter_toxic"]),
        "filter_sara": bool(row["filter_sara"]),
        "filter_promo": bool(row["filter_promo"]),
    }


async def set_group_config(group_id: int, **kwargs):
    """Update konfigurasi grup."""
    allowed = {
        "warn_limit", "enforce_username", "log_channel_id", "ai_enabled",
        "filter_spam", "filter_toxic", "filter_sara", "filter_promo",
    }
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return
    await get_group_config(group_id)
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [group_id]
    db = await get_db()
    await db.execute(
        f"UPDATE groups SET {set_clause} WHERE group_id = ?", values
    )
    await db.commit()


# === Warnings ===

async def add_warning(group_id: int, user_id: int, reason: str, warned_by: int) -> int:
    db = await get_db()
    await db.execute(
        "INSERT INTO warnings (group_id, user_id, reason, warned_by) VALUES (?, ?, ?, ?)",
        (group_id, user_id, reason, warned_by),
    )
    await db.commit()
    cursor = await db.execute(
        "SELECT COUNT(*) FROM warnings WHERE group_id = ? AND user_id = ?",
        (group_id, user_id),
    )
    row = await cursor.fetchone()
    return row[0]


async def get_warnings(group_id: int, user_id: int) -> list:
    db = await get_db()
    cursor = await db.execute(
        "SELECT * FROM warnings WHERE group_id = ? AND user_id = ? ORDER BY timestamp DESC",
        (group_id, user_id),
    )
    rows = await cursor.fetchall()
    return [dict(r) for r in rows]


async def remove_warning(group_id: int, user_id: int) -> int:
    db = await get_db()
    cursor = await db.execute(
        "SELECT id FROM warnings WHERE group_id = ? AND user_id = ? ORDER BY timestamp DESC LIMIT 1",
        (group_id, user_id),
    )
    row = await cursor.fetchone()
    if row:
        await db.execute("DELETE FROM warnings WHERE id = ?", (row[0],))
        await db.commit()
    cursor = await db.execute(
        "SELECT COUNT(*) FROM warnings WHERE group_id = ? AND user_id = ?",
        (group_id, user_id),
    )
    row = await cursor.fetchone()
    return row[0]


async def clear_warnings(group_id: int, user_id: int):
    db = await get_db()
    await db.execute(
        "DELETE FROM warnings WHERE group_id = ? AND user_id = ?",
        (group_id, user_id),
    )
    await db.commit()


# === Ban records ===

async def add_ban_record(group_id: int, user_id: int, reason: str, banned_by: int):
    db = await get_db()
    await db.execute(
        "INSERT INTO banned_users (group_id, user_id, reason, banned_by) VALUES (?, ?, ?, ?)",
        (group_id, user_id, reason, banned_by),
    )
    await db.commit()


# === Username warning tracking ===

async def was_username_warned(group_id: int, user_id: int) -> bool:
    db = await get_db()
    cursor = await db.execute(
        "SELECT 1 FROM username_warned WHERE group_id = ? AND user_id = ?",
        (group_id, user_id),
    )
    return (await cursor.fetchone()) is not None


async def mark_username_warned(group_id: int, user_id: int):
    db = await get_db()
    await db.execute(
        "INSERT OR REPLACE INTO username_warned (group_id, user_id) VALUES (?, ?)",
        (group_id, user_id),
    )
    await db.commit()


async def clear_username_warned(group_id: int, user_id: int):
    db = await get_db()
    await db.execute(
        "DELETE FROM username_warned WHERE group_id = ? AND user_id = ?",
        (group_id, user_id),
    )
    await db.commit()
