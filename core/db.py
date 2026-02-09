import json
import aiosqlite
from typing import List
from .models import Settings

DB_PATH = "moviefinder.sqlite3"

CREATE_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS app_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    settings_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT NOT NULL UNIQUE
);
"""

DEFAULT_QUERIES = [
    "video essay film",
    "film essay",
    "movie analysis",
    "film analysis",
    "cinematography analysis",
    "screenwriting analysis",
    "franchise analysis",
    "series analysis",
    "why it failed video essay",
    "franchise downfall video essay",
]

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(CREATE_SQL)
        cur = await db.execute("SELECT settings_json FROM app_state WHERE id=1")
        row = await cur.fetchone()
        if row is None:
            await db.execute(
                "INSERT INTO app_state (id, settings_json) VALUES (1, ?)",
                (Settings().model_dump_json(ensure_ascii=False),),
            )
        cur = await db.execute("SELECT COUNT(*) FROM queries")
        (cnt,) = await cur.fetchone()
        if cnt == 0:
            await db.executemany(
                "INSERT OR IGNORE INTO queries(query) VALUES (?)",
                [(q,) for q in DEFAULT_QUERIES],
            )
        await db.commit()

async def get_settings() -> Settings:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT settings_json FROM app_state WHERE id=1")
        (raw,) = await cur.fetchone()
        return Settings.model_validate_json(raw)

async def set_settings(s: Settings):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE app_state SET settings_json=? WHERE id=1",
            (s.model_dump_json(ensure_ascii=False),),
        )
        await db.commit()

async def list_queries() -> List[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT query FROM queries ORDER BY query ASC")
        rows = await cur.fetchall()
        return [r[0] for r in rows]

async def add_query(q: str) -> bool:
    q = (q or "").strip()
    if not q:
        return False
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute("INSERT INTO queries(query) VALUES (?)", (q,))
            await db.commit()
            return True
        except Exception:
            return False

async def delete_query(q: str) -> bool:
    q = (q or "").strip()
    if not q:
        return False
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("DELETE FROM queries WHERE query=?", (q,))
        await db.commit()
        return cur.rowcount > 0
