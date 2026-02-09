import json
import aiosqlite
from typing import List, Optional
from datetime import datetime, timezone

from .models import Settings

DB_PATH = "moviefinder.sqlite3"

DEFAULT_QUERIES = [
    "video essay",
    "film essay",
    "movie essay",

    "film analysis",
    "movie analysis",
    "tv show analysis",

    "film breakdown",
    "movie breakdown",
    "scene breakdown",

    "deep dive video essay",
    "retrospective video essay",
    "film criticism",
    "film theory",
    "what went wrong video essay",
    
    "storytelling analysis",
    "screenwriting analysis",
    "cinematography analysis",
    "visual storytelling analysis",
]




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

CREATE TABLE IF NOT EXISTS presets (
    name TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(CREATE_SQL)

        # settings default
        cur = await db.execute("SELECT settings_json FROM app_state WHERE id=1")
        row = await cur.fetchone()
        if row is None:
            await db.execute(
                "INSERT INTO app_state (id, settings_json) VALUES (1, ?)",
                (Settings().model_dump_json(ensure_ascii=False),),
            )

        # queries default
        cur = await db.execute("SELECT COUNT(*) FROM queries")
        (cnt,) = await cur.fetchone()
        if cnt == 0:
            await db.executemany(
                "INSERT OR IGNORE INTO queries(query) VALUES (?)",
                [(q,) for q in DEFAULT_QUERIES],
            )

        await db.commit()

async def ensure_defaults() -> None:
    # idempotent: can be called on every startup
    await init_db()

async def get_settings() -> Settings:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT settings_json FROM app_state WHERE id=1")
        row = await cur.fetchone()
        if row is None:
            # safety net
            s = Settings()
            await db.execute(
                "INSERT INTO app_state (id, settings_json) VALUES (1, ?)",
                (s.model_dump_json(ensure_ascii=False),),
            )
            await db.commit()
            return s
        (raw,) = row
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

async def set_queries(queries: list[str]) -> int:
    cleaned: list[str] = []
    seen: set[str] = set()
    for q in queries or []:
        q = (q or "").strip()
        if not q or q.startswith("/"):
            continue
        if q in seen:
            continue
        cleaned.append(q)
        seen.add(q)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM queries")
        await db.executemany(
            "INSERT OR IGNORE INTO queries(query) VALUES (?)",
            [(q,) for q in cleaned],
        )
        await db.commit()
        return len(cleaned)

# -------- Presets (global) --------
async def list_presets() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT name, created_at FROM presets ORDER BY created_at DESC")
        rows = await cur.fetchall()
        return [{"name": r[0], "created_at": r[1]} for r in rows]

async def save_preset(name: str, payload: dict) -> None:
    name = (name or "").strip()
    if not name:
        raise ValueError("Preset name is empty")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO presets(name, payload_json, created_at) VALUES (?, ?, ?)",
            (name, json.dumps(payload, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
        )
        await db.commit()

async def load_preset(name: str) -> Optional[dict]:
    name = (name or "").strip()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT payload_json FROM presets WHERE name = ?", (name,))
        row = await cur.fetchone()
        if not row:
            return None
        return json.loads(row[0])

async def delete_preset(name: str) -> bool:
    name = (name or "").strip()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("DELETE FROM presets WHERE name = ?", (name,))
        await db.commit()
        return cur.rowcount > 0
async def ensure_default_queries():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executemany(
            "INSERT OR IGNORE INTO queries(query) VALUES (?)",
            [(q,) for q in DEFAULT_QUERIES],
        )
        await db.commit()
