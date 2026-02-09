import os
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
