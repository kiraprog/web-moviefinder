# scaffold.py
from pathlib import Path

FILES = {
"requirements.txt": """fastapi
uvicorn[standard]
jinja2
aiohttp
aiosqlite
certifi
pydantic
""",
"app.py": """import os
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from typing import Dict, Any

from core.db import init_db, get_settings, set_settings, list_queries, add_query, delete_query
from core.models import Settings
from core.yt import run_search

YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()

app = FastAPI(title="MovieFinder Web")
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


class QueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)


@app.on_event("startup")
async def startup():
    await init_db()


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    s = await get_settings()
    qs = await list_queries()
    return templates.TemplateResponse("index.html", {
        "request": request,
        "settings": s.model_dump(),
        "queries": qs,
    })


@app.get("/api/state")
async def api_state() -> Dict[str, Any]:
    s = await get_settings()
    qs = await list_queries()
    return {"settings": s.model_dump(), "queries": qs}


@app.put("/api/settings")
async def api_set_settings(payload: Settings):
    await set_settings(payload)
    return {"ok": True}


@app.post("/api/queries")
async def api_add_query(payload: QueryIn):
    ok = await add_query(payload.query)
    if not ok:
        raise HTTPException(status_code=400, detail="Не получилось добавить (пусто или уже есть).")
    return {"ok": True}


@app.delete("/api/queries")
async def api_delete_query(q: str):
    ok = await delete_query(q)
    if not ok:
        raise HTTPException(status_code=404, detail="Такого запроса нет.")
    return {"ok": True}


@app.post("/api/run")
async def api_run():
    if not YOUTUBE_API_KEY:
        raise HTTPException(status_code=500, detail="Нет переменной окружения YOUTUBE_API_KEY.")
    s = await get_settings()
    qs = await list_queries()
    hits, dbg = await run_search(YOUTUBE_API_KEY, qs, s)
    return {"hits": hits, "debug": dbg}
""",
"core/models.py": """from pydantic import BaseModel, Field
from typing import List, Optional, Literal

Order = Literal["date", "relevance", "viewCount", "rating", "title"]
SafeSearch = Literal["none", "moderate", "strict"]
ScoringMode = Literal[
    "ratio_then_views_per_day",
    "views_per_day_then_ratio",
    "ratio_only",
    "views_only",
]

class Settings(BaseModel):
    days_back: int = Field(default=90, ge=1, le=365)
    max_results_per_query: int = Field(default=25, ge=1, le=50)
    order: Order = "date"
    relevance_language: str = Field(default="en", min_length=2, max_length=10)
    region_code: Optional[str] = Field(default=None, min_length=2, max_length=2)
    safe_search: SafeSearch = "none"

    min_minutes: int = Field(default=8, ge=1, le=300)
    max_minutes: Optional[int] = Field(default=None, ge=1, le=600)
    min_views: int = Field(default=0, ge=0, le=10_000_000_000)
    max_age_days: Optional[int] = Field(default=None, ge=1, le=365)

    require_english: bool = True
    english_max_non_ascii_ratio: float = Field(default=0.10, ge=0.0, le=1.0)

    title_exclude_words: List[str] = Field(default_factory=lambda: [
        "trailer", "clip", "scene", "shorts", "edit", "teaser", "reaction"
    ])
    title_must_contain: List[str] = Field(default_factory=list)
    title_must_not_contain: List[str] = Field(default_factory=list)

    min_subs: Optional[int] = Field(default=None, ge=0, le=1_000_000_000)
    max_subs: Optional[int] = Field(default=None, ge=0, le=1_000_000_000)

    enable_mid_range: bool = True
    mid_range_min_subs: int = Field(default=5_000, ge=0)
    mid_range_max_subs: int = Field(default=50_000, ge=0)
    subs_5k_50k_ratio_thr: float = Field(default=2.0, ge=0.0, le=100.0)

    enable_big_range: bool = True
    big_range_min_subs: int = Field(default=100_000, ge=0)
    subs_100k_plus_ratio_thr: float = Field(default=1.5, ge=0.0, le=100.0)

    near_miss_factor: float = Field(default=0.9, ge=0.0, le=1.0)

    max_final_results: int = Field(default=25, ge=1, le=200)
    scoring_mode: ScoringMode = "ratio_then_views_per_day"
""",
"core/db.py": """import json
import aiosqlite
from typing import List
from .models import Settings

DB_PATH = "moviefinder.sqlite3"

CREATE_SQL = \"""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS app_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    settings_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT NOT NULL UNIQUE
);
\"""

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
""",
"core/yt.py": """import re
import ssl
import certifi
import aiohttp
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Tuple, Any, Optional
from .models import Settings

YT_BASE = "https://www.googleapis.com/youtube/v3"
HTTP_TIMEOUT = aiohttp.ClientTimeout(total=30)
SSL_CTX = ssl.create_default_context(cafile=certifi.where())

def iso(dt: datetime) -> str:
    dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    return dt.isoformat().replace("+00:00", "Z")

def parse_dt(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def parse_duration_iso8601(dur: str) -> int:
    m = re.match(r"PT(?:(\\d+)H)?(?:(\\d+)M)?(?:(\\d+)S)?", dur or "")
    if not m:
        return 0
    h = int(m.group(1) or 0)
    mi = int(m.group(2) or 0)
    sec = int(m.group(3) or 0)
    return h * 3600 + mi * 60 + sec

def non_ascii_ratio(text: str) -> float:
    if not text:
        return 0.0
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    return non_ascii / max(len(text), 1)

def title_has_any(title: str, words: List[str]) -> bool:
    t = (title or "").lower()
    return any(w.lower() in t for w in words if w.strip())

def title_must(title: str, must: List[str]) -> bool:
    if not must:
        return True
    t = (title or "").lower()
    return all(m.lower() in t for m in must if m.strip())

def channel_threshold(subs: int, s: Settings) -> Optional[float]:
    if s.enable_mid_range and s.mid_range_min_subs <= subs <= s.mid_range_max_subs:
        return s.subs_5k_50k_ratio_thr
    if s.enable_big_range and subs >= s.big_range_min_subs:
        return s.subs_100k_plus_ratio_thr
    return None

async def yt_get(session: aiohttp.ClientSession, api_key: str, path: str, params: Dict) -> Dict:
    params = dict(params)
    params["key"] = api_key
    async with session.get(f"{YT_BASE}/{path}", params=params) as r:
        data = await r.json()
        if r.status != 200:
            raise RuntimeError(f"YouTube API error {r.status}: {data}")
        return data

async def search_ids(session: aiohttp.ClientSession, api_key: str, q: str, published_after: str, s: Settings) -> List[str]:
    params = {
        "part": "snippet",
        "type": "video",
        "q": q,
        "maxResults": min(s.max_results_per_query, 50),
        "order": s.order,
        "publishedAfter": published_after,
        "relevanceLanguage": s.relevance_language,
        "safeSearch": s.safe_search,
    }
    if s.region_code:
        params["regionCode"] = s.region_code
    data = await yt_get(session, api_key, "search", params)
    out: List[str] = []
    for item in data.get("items", []):
        vid = item.get("id", {}).get("videoId")
        if vid:
            out.append(vid)
    return out

async def fetch_videos(session: aiohttp.ClientSession, api_key: str, video_ids: List[str]) -> Dict[str, Dict]:
    out: Dict[str, Dict] = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        data = await yt_get(session, api_key, "videos", {
            "part": "snippet,contentDetails,statistics",
            "id": ",".join(batch),
        })
        for item in data.get("items", []):
            out[item["id"]] = item
    return out

async def fetch_channels(session: aiohttp.ClientSession, api_key: str, channel_ids: List[str]) -> Dict[str, Dict]:
    out: Dict[str, Dict] = {}
    for i in range(0, len(channel_ids), 50):
        batch = channel_ids[i:i + 50]
        data = await yt_get(session, api_key, "channels", {
            "part": "snippet,statistics",
            "id": ",".join(batch),
        })
        for item in data.get("items", []):
            out[item["id"]] = item
    return out

def score_sort(hits: List[Dict[str, Any]], scoring_mode: str):
    if scoring_mode == "views_per_day_then_ratio":
        hits.sort(key=lambda x: (x["viewsPerDay"], x["ratio"]), reverse=True)
    elif scoring_mode == "ratio_only":
        hits.sort(key=lambda x: x["ratio"], reverse=True)
    elif scoring_mode == "views_only":
        hits.sort(key=lambda x: x["views"], reverse=True)
    else:
        hits.sort(key=lambda x: (x["ratio"], x["viewsPerDay"]), reverse=True)

async def run_search(api_key: str, queries: List[str], s: Settings) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    published_after = iso(datetime.now(timezone.utc) - timedelta(days=s.days_back))
    dbg = {"queries": queries, "ids_total": 0, "videos_loaded": 0, "skip_reason": {
        "bad_title_or_excluded": 0, "must_not_contain": 0, "must_contain_missing": 0,
        "not_english": 0, "too_short": 0, "too_long": 0, "too_few_views": 0, "too_old": 0,
        "no_subs": 0, "subs_out_of_bounds": 0, "subs_not_in_ranges": 0, "ratio_low": 0,
    }, "near_misses": [], "search_errors": []}

    connector = aiohttp.TCPConnector(ssl=SSL_CTX)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30), connector=connector) as session:
        ids: List[str] = []
        for q in queries:
            q = (q or "").strip()
            if not q:
                continue
            try:
                ids.extend(await search_ids(session, api_key, q, published_after, s))
            except Exception as e:
                dbg["search_errors"].append(f"{q}: {e}")
                continue

        ids = list(dict.fromkeys(ids))
        dbg["ids_total"] = len(ids)

        videos = await fetch_videos(session, api_key, ids)
        dbg["videos_loaded"] = len(videos)

        channel_ids = list(dict.fromkeys(v["snippet"]["channelId"] for v in videos.values()))
        channels = await fetch_channels(session, api_key, channel_ids)

        now = datetime.now(timezone.utc)
        hits: List[Dict[str, Any]] = []

        for vid, v in videos.items():
            sn = v.get("snippet", {})
            st = v.get("statistics", {})
            cd = v.get("contentDetails", {})

            title = sn.get("title", "") or ""
            desc = sn.get("description", "") or ""
            if not title or title_has_any(title, s.title_exclude_words):
                dbg["skip_reason"]["bad_title_or_excluded"] += 1
                continue
            if s.title_must_not_contain and title_has_any(title, s.title_must_not_contain):
                dbg["skip_reason"]["must_not_contain"] += 1
                continue
            if not title_must(title, s.title_must_contain):
                dbg["skip_reason"]["must_contain_missing"] += 1
                continue
            if s.require_english and non_ascii_ratio(title + " " + desc) > s.english_max_non_ascii_ratio:
                dbg["skip_reason"]["not_english"] += 1
                continue

            duration_sec = parse_duration_iso8601(cd.get("duration", "PT0S"))
            minutes = duration_sec / 60.0
            if minutes < s.min_minutes:
                dbg["skip_reason"]["too_short"] += 1
                continue
            if s.max_minutes is not None and minutes > s.max_minutes:
                dbg["skip_reason"]["too_long"] += 1
                continue

            try:
                views = int(st.get("viewCount", "0"))
            except Exception:
                views = 0
            if views < s.min_views:
                dbg["skip_reason"]["too_few_views"] += 1
                continue

            published_at = parse_dt(sn.get("publishedAt"))
            age_days = max((now - published_at).days, 0) + 1
            if s.max_age_days is not None and age_days > s.max_age_days:
                dbg["skip_reason"]["too_old"] += 1
                continue

            ch_id = sn.get("channelId")
            ch = channels.get(ch_id, {})
            subs_raw = (ch.get("statistics", {}) or {}).get("subscriberCount")
            if subs_raw is None:
                dbg["skip_reason"]["no_subs"] += 1
                continue
            try:
                subs = int(subs_raw)
            except Exception:
                dbg["skip_reason"]["no_subs"] += 1
                continue

            if s.min_subs is not None and subs < s.min_subs:
                dbg["skip_reason"]["subs_out_of_bounds"] += 1
                continue
            if s.max_subs is not None and subs > s.max_subs:
                dbg["skip_reason"]["subs_out_of_bounds"] += 1
                continue

            thr = channel_threshold(subs, s)
            if thr is None:
                dbg["skip_reason"]["subs_not_in_ranges"] += 1
                continue

            ratio = views / subs if subs > 0 else 0.0
            if ratio < thr:
                dbg["skip_reason"]["ratio_low"] += 1
                if ratio >= thr * s.near_miss_factor:
                    dbg["near_misses"].append({"url": f"https://www.youtube.com/watch?v={vid}", "title": title,
                                              "ratio": ratio, "thr": thr, "subs": subs, "views": views})
                continue

            views_per_day = views / age_days
            hits.append({
                "video_id": vid,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "title": title,
                "channel": sn.get("channelTitle", ""),
                "publishedAt": sn.get("publishedAt", ""),
                "subs": subs, "views": views, "ratio": ratio,
                "viewsPerDay": views_per_day, "ageDays": age_days,
                "minutes": int(duration_sec // 60),
            })

        score_sort(hits, s.scoring_mode)
        dbg["near_misses"].sort(key=lambda x: x["ratio"], reverse=True)
        hits = hits[: s.max_final_results]
        return hits, dbg
""",
"templates/index.html": """<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>MovieFinder — Web Panel</title>
  <script defer src="/static/app.js"></script>
  <style>
    body { font-family: system-ui, -apple-system, Segoe UI, Roboto, Arial; margin: 20px; }
    .grid { display: grid; grid-template-columns: 420px 420px 1fr; gap: 16px; align-items: start; }
    .card { border: 1px solid #ddd; border-radius: 12px; padding: 14px; background: #fff; }
    h1 { margin: 0 0 10px; }
    h2 { margin: 0 0 10px; font-size: 16px; }
    label { display: block; font-size: 13px; margin: 8px 0 4px; }
    input, select, textarea, button { width: 100%; padding: 8px; font-size: 14px; box-sizing: border-box; }
    textarea { min-height: 70px; }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .row3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px; }
    .muted { color: #666; font-size: 12px; }
    button { cursor: pointer; }
    .btnrow { display:flex; gap:10px; }
    .btnrow button { width: auto; }
    .hit { border: 1px solid #eee; border-radius: 10px; padding: 10px; margin: 10px 0; }
    .hit .t { font-weight: 700; margin-bottom: 4px; }
    .hit .m { color:#666; font-size:12px; margin-bottom: 4px; }
    ul { padding-left: 18px; }
    .danger { color: #b00020; }
  </style>
</head>

<body>
  <h1>MovieFinder — Web Panel</h1>
  <div class="muted">Все настройки сохраняются в SQLite. Нажми <b>Run</b> — получишь выдачу + диагностику.</div>

  <div class="grid" style="margin-top:14px;">
    <div class="card">
      <h2>Queries</h2>
      <div class="row">
        <input id="new_query" placeholder="film essay" />
        <button id="add_query_btn">Add</button>
      </div>
      <div style="margin-top:10px;">
        <ul id="queries_list"></ul>
      </div>
      <div class="muted">Подсказка: 8–15 запросов обычно достаточно.</div>
      <div id="queries_status" class="muted"></div>
    </div>

    <div class="card">
      <h2>Settings</h2>
      <h3 style="margin:8px 0 6px; font-size:14px;">Search</h3>
      <div class="row">
        <div><label>days_back</label><input id="days_back" type="number" min="1" max="365"></div>
        <div><label>max_results_per_query</label><input id="max_results_per_query" type="number" min="1" max="50"></div>
      </div>
      <div class="row">
        <div><label>order</label>
          <select id="order">
            <option value="date">date</option><option value="relevance">relevance</option>
            <option value="viewCount">viewCount</option><option value="rating">rating</option>
            <option value="title">title</option>
          </select>
        </div>
        <div><label>safeSearch</label>
          <select id="safe_search">
            <option value="none">none</option><option value="moderate">moderate</option><option value="strict">strict</option>
          </select>
        </div>
      </div>
      <div class="row">
        <div><label>relevanceLanguage</label><input id="relevance_language" placeholder="en"></div>
        <div><label>regionCode (опц.)</label><input id="region_code" placeholder="US"></div>
      </div>

      <h3 style="margin:12px 0 6px; font-size:14px;">Video filters</h3>
      <div class="row">
        <div><label>min_minutes</label><input id="min_minutes" type="number" min="1" max="300"></div>
        <div><label>max_minutes (опц.)</label><input id="max_minutes" type="number" min="1" max="600"></div>
      </div>
      <div class="row">
        <div><label>min_views</label><input id="min_views" type="number" min="0"></div>
        <div><label>max_age_days (опц.)</label><input id="max_age_days" type="number" min="1" max="365"></div>
      </div>
      <div class="row">
        <div><label>require_english</label>
          <select id="require_english"><option value="true">true</option><option value="false">false</option></select>
        </div>
        <div><label>english_max_non_ascii_ratio</label><input id="english_max_non_ascii_ratio" type="number" step="0.01" min="0" max="1"></div>
      </div>

      <label>title_exclude_words (по одному в строке)</label>
      <textarea id="title_exclude_words"></textarea>

      <div class="row">
        <div><label>title_must_contain (по одному в строке)</label><textarea id="title_must_contain"></textarea></div>
        <div><label>title_must_not_contain (по одному в строке)</label><textarea id="title_must_not_contain"></textarea></div>
      </div>

      <h3 style="margin:12px 0 6px; font-size:14px;">Channel / ratio</h3>
      <div class="row">
        <div><label>min_subs (опц.)</label><input id="min_subs" type="number" min="0"></div>
        <div><label>max_subs (опц.)</label><input id="max_subs" type="number" min="0"></div>
      </div>

      <div class="row">
        <div><label>enable_mid_range (5k–50k)</label>
          <select id="enable_mid_range"><option value="true">true</option><option value="false">false</option></select>
        </div>
        <div><label>subs_5k_50k_ratio_thr</label><input id="subs_5k_50k_ratio_thr" type="number" step="0.1" min="0" max="100"></div>
      </div>

      <div class="row3">
        <div><label>mid_range_min_subs</label><input id="mid_range_min_subs" type="number" min="0"></div>
        <div><label>mid_range_max_subs</label><input id="mid_range_max_subs" type="number" min="0"></div>
        <div><label>near_miss_factor</label><input id="near_miss_factor" type="number" step="0.01" min="0" max="1"></div>
      </div>

      <div class="row">
        <div><label>enable_big_range (100k+)</label>
          <select id="enable_big_range"><option value="true">true</option><option value="false">false</option></select>
        </div>
        <div><label>subs_100k_plus_ratio_thr</label><input id="subs_100k_plus_ratio_thr" type="number" step="0.1" min="0" max="100"></div>
      </div>

      <div class="row">
        <div><label>big_range_min_subs</label><input id="big_range_min_subs" type="number" min="0"></div>
        <div><label>scoring_mode</label>
          <select id="scoring_mode">
            <option value="ratio_then_views_per_day">ratio_then_views_per_day</option>
            <option value="views_per_day_then_ratio">views_per_day_then_ratio</option>
            <option value="ratio_only">ratio_only</option>
            <option value="views_only">views_only</option>
          </select>
        </div>
      </div>

      <h3 style="margin:12px 0 6px; font-size:14px;">Output</h3>
      <div class="row">
        <div><label>max_final_results</label><input id="max_final_results" type="number" min="1" max="200"></div>
        <div><label class="muted"> </label><button id="save_btn">Save settings</button></div>
      </div>
      <div id="settings_status" class="muted"></div>
    </div>

    <div class="card">
      <h2>Run</h2>
      <div class="btnrow">
        <button id="run_btn">Run</button>
        <button id="reload_btn">Reload state</button>
      </div>
      <div id="run_status" class="muted"></div>

      <h3 style="margin:12px 0 6px; font-size:14px;">Results</h3>
      <div id="hits"></div>

      <h3 style="margin:12px 0 6px; font-size:14px;">Debug</h3>
      <pre id="debug" style="white-space: pre-wrap; font-size: 12px;"></pre>
    </div>
  </div>
</body>
</html>
""",
"static/app.js": """async function json(url, opts = {}) {
  const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

function asBool(v) { return String(v) === "true"; }

function linesToList(text) {
  return (text || "").split("\\n").map(s => s.trim()).filter(Boolean);
}

function listToLines(arr) {
  return (arr || []).join("\\n");
}

function setVal(id, v) {
  const el = document.getElementById(id);
  el.value = (v === null || v === undefined) ? "" : String(v);
}

function getVal(id) { return document.getElementById(id).value; }

function renderQueries(qs) {
  const ul = document.getElementById("queries_list");
  ul.innerHTML = "";
  for (const q of qs) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${q}</span>
      <button data-q="${q}" class="delq" style="width:auto; margin-left:8px;">Delete</button>`;
    ul.appendChild(li);
  }
}

function renderHits(hits) {
  const el = document.getElementById("hits");
  el.innerHTML = "";
  if (!hits?.length) { el.innerHTML = "<div class='muted'>Ничего не найдено.</div>"; return; }
  for (const h of hits) {
    const div = document.createElement("div");
    div.className = "hit";
    div.innerHTML = `
      <div class="t">${h.title}</div>
      <div class="m">${h.channel} — ${Number(h.subs).toLocaleString()} subs — ${Number(h.views).toLocaleString()} views
        — ratio ${Number(h.ratio).toFixed(2)}× — ${h.minutes} min — ${h.ageDays}d</div>
      <div><a href="${h.url}" target="_blank" rel="noopener">Open</a></div>`;
    el.appendChild(div);
  }
}

function fillSettings(s) {
  setVal("days_back", s.days_back);
  setVal("max_results_per_query", s.max_results_per_query);
  setVal("order", s.order);
  setVal("safe_search", s.safe_search);
  setVal("relevance_language", s.relevance_language);
  setVal("region_code", s.region_code);

  setVal("min_minutes", s.min_minutes);
  setVal("max_minutes", s.max_minutes);
  setVal("min_views", s.min_views);
  setVal("max_age_days", s.max_age_days);

  setVal("require_english", String(s.require_english));
  setVal("english_max_non_ascii_ratio", s.english_max_non_ascii_ratio);

  setVal("title_exclude_words", listToLines(s.title_exclude_words));
  setVal("title_must_contain", listToLines(s.title_must_contain));
  setVal("title_must_not_contain", listToLines(s.title_must_not_contain));

  setVal("min_subs", s.min_subs);
  setVal("max_subs", s.max_subs);

  setVal("enable_mid_range", String(s.enable_mid_range));
  setVal("mid_range_min_subs", s.mid_range_min_subs);
  setVal("mid_range_max_subs", s.mid_range_max_subs);
  setVal("subs_5k_50k_ratio_thr", s.subs_5k_50k_ratio_thr);

  setVal("enable_big_range", String(s.enable_big_range));
  setVal("big_range_min_subs", s.big_range_min_subs);
  setVal("subs_100k_plus_ratio_thr", s.subs_100k_plus_ratio_thr);

  setVal("near_miss_factor", s.near_miss_factor);

  setVal("max_final_results", s.max_final_results);
  setVal("scoring_mode", s.scoring_mode);
}

function collectSettings() {
  return {
    days_back: Number(getVal("days_back")),
    max_results_per_query: Number(getVal("max_results_per_query")),
    order: getVal("order"),
    relevance_language: getVal("relevance_language") || "en",
    region_code: (getVal("region_code") || "").trim() || null,
    safe_search: getVal("safe_search"),

    min_minutes: Number(getVal("min_minutes")),
    max_minutes: (getVal("max_minutes").trim() ? Number(getVal("max_minutes")) : null),
    min_views: Number(getVal("min_views") || 0),
    max_age_days: (getVal("max_age_days").trim() ? Number(getVal("max_age_days")) : null),

    require_english: asBool(getVal("require_english")),
    english_max_non_ascii_ratio: Number(getVal("english_max_non_ascii_ratio")),

    title_exclude_words: linesToList(getVal("title_exclude_words")),
    title_must_contain: linesToList(getVal("title_must_contain")),
    title_must_not_contain: linesToList(getVal("title_must_not_contain")),

    min_subs: (getVal("min_subs").trim() ? Number(getVal("min_subs")) : null),
    max_subs: (getVal("max_subs").trim() ? Number(getVal("max_subs")) : null),

    enable_mid_range: asBool(getVal("enable_mid_range")),
    mid_range_min_subs: Number(getVal("mid_range_min_subs")),
    mid_range_max_subs: Number(getVal("mid_range_max_subs")),
    subs_5k_50k_ratio_thr: Number(getVal("subs_5k_50k_ratio_thr")),

    enable_big_range: asBool(getVal("enable_big_range")),
    big_range_min_subs: Number(getVal("big_range_min_subs")),
    subs_100k_plus_ratio_thr: Number(getVal("subs_100k_plus_ratio_thr")),

    near_miss_factor: Number(getVal("near_miss_factor")),

    max_final_results: Number(getVal("max_final_results")),
    scoring_mode: getVal("scoring_mode"),
  };
}

async function loadState() {
  const st = document.getElementById("run_status");
  st.textContent = "Loading…";
  const data = await json("/api/state");
  renderQueries(data.queries);
  fillSettings(data.settings);
  st.textContent = "Loaded ✅";
}

document.addEventListener("click", async (e) => {
  if (e.target?.classList?.contains("delq")) {
    const q = e.target.getAttribute("data-q");
    const st = document.getElementById("queries_status");
    st.textContent = "Deleting…";
    try {
      await json(`/api/queries?q=${encodeURIComponent(q)}`, { method: "DELETE" });
      await loadState();
      st.textContent = "Deleted ✅";
    } catch (err) {
      st.textContent = `Error: ${err.message}`;
    }
  }
});

document.getElementById("add_query_btn").addEventListener("click", async () => {
  const q = document.getElementById("new_query").value.trim();
  const st = document.getElementById("queries_status");
  st.textContent = "Adding…";
  try {
    await json("/api/queries", { method: "POST", body: JSON.stringify({ query: q }) });
    document.getElementById("new_query").value = "";
    await loadState();
    st.textContent = "Added ✅";
  } catch (err) {
    st.textContent = `Error: ${err.message}`;
  }
});

document.getElementById("save_btn").addEventListener("click", async () => {
  const st = document.getElementById("settings_status");
  st.textContent = "Saving…";
  try {
    const payload = collectSettings();
    await json("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
    st.textContent = "Saved ✅";
  } catch (err) {
    st.innerHTML = `<span class="danger">Error:</span> ${err.message}`;
  }
});

document.getElementById("run_btn").addEventListener("click", async () => {
  const st = document.getElementById("run_status");
  st.textContent = "Running…";
  document.getElementById("debug").textContent = "";
  document.getElementById("hits").innerHTML = "";
  try {
    const data = await json("/api/run", { method: "POST" });
    renderHits(data.hits);
    document.getElementById("debug").textContent = JSON.stringify(data.debug, null, 2);
    st.textContent = "Done ✅";
  } catch (err) {
    st.innerHTML = `<span class="danger">Error:</span> ${err.message}`;
  }
});

document.getElementById("reload_btn").addEventListener("click", loadState);
loadState().catch(err => {
  document.getElementById("run_status").innerHTML = `<span class="danger">Error:</span> ${err.message}`;
});
"""
}

def main():
    Path("core").mkdir(exist_ok=True)
    Path("templates").mkdir(exist_ok=True)
    Path("static").mkdir(exist_ok=True)

    for path, content in FILES.items():
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        print("wrote", p)

    # make core a package
    init = Path("core/__init__.py")
    if not init.exists():
        init.write_text("", encoding="utf-8")
        print("wrote", init)

if __name__ == "__main__":
    main()
