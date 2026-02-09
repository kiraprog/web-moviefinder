import os
from typing import Dict, Any
from core.db import init_db, ensure_default_queries
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from core.db import (
    ensure_defaults,
    get_settings, set_settings,
    list_queries, add_query, delete_query, set_queries,
    list_presets, save_preset, load_preset, delete_preset,
)
from core.models import Settings
from core.yt import run_search

YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()

app = FastAPI(title="MovieFinder Web")
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


class QueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)


class PresetSaveIn(BaseModel):
    name: str
    settings: dict
    queries: list[str]
    ui: dict | None = None


class QueriesSetIn(BaseModel):
    queries: list[str]


@app.on_event("startup")
async def startup():
    await init_db()
    await ensure_default_queries()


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


@app.post("/api/queries/set")
async def api_queries_set(payload: QueriesSetIn):
    n = await set_queries(payload.queries)
    return {"ok": True, "count": n}


from fastapi import HTTPException

@app.post("/api/run")
async def api_run():
    if not YOUTUBE_API_KEY:
        raise HTTPException(status_code=500, detail="Missing YOUTUBE_API_KEY env var.")
    s = await get_settings()
    qs = await list_queries()
    try:
        hits, dbg = await run_search(YOUTUBE_API_KEY, qs, s)
        return {"hits": hits, "debug": dbg}
    except RuntimeError as e:
        msg = str(e)
        # quota exceeded from YouTube
        if "quotaExceeded" in msg or "exceeded your" in msg:
            raise HTTPException(
                status_code=429,
                detail="YouTube quota exceeded — квота на сегодня закончилась. Попробуй позже или сократи настройки (days/results)."
            )
        raise HTTPException(status_code=500, detail=msg)

@app.get("/api/presets")
async def api_presets_list():
    return {"presets": await list_presets()}


@app.post("/api/presets")
async def api_presets_save(payload: PresetSaveIn):
    await save_preset(payload.name, payload.model_dump())
    return {"ok": True}


@app.get("/api/presets/{name}")
async def api_presets_load(name: str):
    data = await load_preset(name)
    if not data:
        return {"ok": False, "error": "Preset not found"}
    return {"ok": True, "preset": data}


@app.delete("/api/presets/{name}")
async def api_presets_delete(name: str):
    ok = await delete_preset(name)
    return {"ok": ok}

@app.get("/api/whoami")
async def whoami():
    return {"key_tail": (YOUTUBE_API_KEY[-6:] if YOUTUBE_API_KEY else None)}


