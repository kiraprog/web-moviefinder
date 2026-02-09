#!/usr/bin/env python3
from __future__ import annotations
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent

FILES = {
    "db": ROOT / "core" / "db.py",
    "yt": ROOT / "core" / "yt.py",
    "app": ROOT / "app.py",
    "html": ROOT / "templates" / "index.html",
    "js": ROOT / "static" / "app.js",
}

def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")

def write(p: Path, s: str) -> None:
    p.write_text(s, encoding="utf-8")

def ensure_import(text: str, imp_line: str) -> str:
    if imp_line in text:
        return text
    # вставим после первых import-блоков
    m = re.search(r"^(?:import .+\n|from .+ import .+\n)+", text, re.M)
    if not m:
        return imp_line + "\n" + text
    return text[:m.end()] + imp_line + "\n" + text[m.end():]

def patch_db():
    p = FILES["db"]
    t = read(p)

    # imports
    t = ensure_import(t, "import json")
    t = ensure_import(t, "from datetime import datetime, timezone")

    # presets table inside CREATE_SQL
    if "CREATE TABLE IF NOT EXISTS presets" not in t:
        t = re.sub(
            r'(CREATE TABLE IF NOT EXISTS seen\s*\([\s\S]*?\);\s*)("""\s*)',
            r'\1\nCREATE TABLE IF NOT EXISTS presets (\n'
            r'    chat_id INTEGER NOT NULL,\n'
            r'    name TEXT NOT NULL,\n'
            r'    payload_json TEXT NOT NULL,\n'
            r'    created_at TEXT NOT NULL,\n'
            r'    PRIMARY KEY (chat_id, name),\n'
            r'    FOREIGN KEY(chat_id) REFERENCES chats(chat_id) ON DELETE CASCADE\n'
            r');\n\n\2',
            t,
            count=1
        )

    # add functions if missing
    if "async def set_queries(" not in t:
        t += "\n\n" + """
async def set_queries(chat_id: int, queries: list[str]) -> int:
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
        await ensure_chat(db, chat_id)
        await db.execute("DELETE FROM queries WHERE chat_id = ?", (chat_id,))
        await db.executemany(
            "INSERT OR IGNORE INTO queries(chat_id, query) VALUES (?, ?)",
            [(chat_id, q) for q in cleaned],
        )
        await db.commit()
        return len(cleaned)
""".lstrip()

    if "async def list_presets(" not in t:
        t += "\n\n" + """
async def list_presets(chat_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        await ensure_chat(db, chat_id)
        cur = await db.execute(
            "SELECT name, created_at FROM presets WHERE chat_id = ? ORDER BY created_at DESC",
            (chat_id,),
        )
        rows = await cur.fetchall()
        return [{"name": r[0], "created_at": r[1]} for r in rows]


async def save_preset(chat_id: int, name: str, payload: dict) -> None:
    name = (name or "").strip()
    if not name:
        raise ValueError("Preset name is empty")
    async with aiosqlite.connect(DB_PATH) as db:
        await ensure_chat(db, chat_id)
        await db.execute(
            "INSERT OR REPLACE INTO presets(chat_id, name, payload_json, created_at) VALUES (?, ?, ?, ?)",
            (chat_id, name, json.dumps(payload, ensure_ascii=False), datetime.now(timezone.utc).isoformat()),
        )
        await db.commit()


async def load_preset(chat_id: int, name: str) -> dict | None:
    name = (name or "").strip()
    async with aiosqlite.connect(DB_PATH) as db:
        await ensure_chat(db, chat_id)
        cur = await db.execute(
            "SELECT payload_json FROM presets WHERE chat_id = ? AND name = ?",
            (chat_id, name),
        )
        row = await cur.fetchone()
        if not row:
            return None
        return json.loads(row[0])


async def delete_preset(chat_id: int, name: str) -> bool:
    name = (name or "").strip()
    async with aiosqlite.connect(DB_PATH) as db:
        await ensure_chat(db, chat_id)
        cur = await db.execute(
            "DELETE FROM presets WHERE chat_id = ? AND name = ?",
            (chat_id, name),
        )
        await db.commit()
        return cur.rowcount > 0
""".lstrip()

    write(p, t)

def patch_yt():
    p = FILES["yt"]
    t = read(p)

    if '"thumb":' in t:
        return

    # Найдём hits.append({ ... "publishedAt": ... })
    # и вставим расчёт thumbs/thumb прямо перед hits.append, а также поле thumb в dict.
    # Это сработает на твоей текущей структуре.
    m = re.search(r"(\n\s*)hits\.append\(\{\s*\n([\s\S]*?)\n\1\}\)", t)
    if not m:
        # ничего не трогаем, чтобы не сломать
        return

    indent = m.group(1)
    block = m.group(0)

    if "thumbs = (sn.get(" in t:
        return

    thumb_calc = (
        f"{indent}thumbs = (sn.get(\"thumbnails\") or {{}})\n"
        f"{indent}thumb = (\n"
        f"{indent}    (thumbs.get(\"maxres\") or {{}}).get(\"url\")\n"
        f"{indent}    or (thumbs.get(\"standard\") or {{}}).get(\"url\")\n"
        f"{indent}    or (thumbs.get(\"high\") or {{}}).get(\"url\")\n"
        f"{indent}    or (thumbs.get(\"medium\") or {{}}).get(\"url\")\n"
        f"{indent}    or (thumbs.get(\"default\") or {{}}).get(\"url\")\n"
        f"{indent})\n\n"
    )

    # Insert "thumb": thumb after publishedAt if present, else near top
    if '"publishedAt"' in block:
        block2 = re.sub(
            r'("publishedAt"\s*:\s*[^,\n]+,)',
            r'\1\n' + indent + '    "thumb": thumb,',
            block,
            count=1
        )
    else:
        block2 = block.replace("{", "{\n" + indent + '    "thumb": thumb,', 1)

    # Put thumb_calc right before hits.append block (first occurrence close to it)
    t2 = t.replace(block, thumb_calc + block2, 1)
    write(p, t2)

def patch_app():
    p = FILES["app"]
    t = read(p)

    # pydantic import
    if "BaseModel" not in t:
        t = ensure_import(t, "from pydantic import BaseModel")

    # ensure CHAT_ID
    if re.search(r"^\s*CHAT_ID\s*=", t, re.M) is None:
        # put after app creation
        t = re.sub(r"(app\s*=\s*FastAPI\(\)\s*\n)", r"\1\nCHAT_ID = 1\n", t, count=1)

    # extend db imports
    if "list_presets" not in t:
        # add to existing "from core.db import ..."
        t = re.sub(
            r"from core\.db import ([^\n]+)\n",
            lambda m: m.group(0) if "list_presets" in m.group(0)
            else "from core.db import " + m.group(1).strip() + ", list_presets, save_preset, load_preset, delete_preset, set_queries\n",
            t,
            count=1
        )

    # models
    if "class PresetSaveIn" not in t:
        insert_models = """
class PresetSaveIn(BaseModel):
    name: str
    settings: dict
    queries: list[str]
    ui: dict | None = None

class QueriesSetIn(BaseModel):
    queries: list[str]
"""
        # insert after CHAT_ID
        t = re.sub(r"(CHAT_ID\s*=\s*\d+\s*\n)", r"\1\n" + insert_models + "\n", t, count=1)

    # endpoints
    if "/api/presets" not in t:
        endpoints = """
@app.get("/api/presets")
async def api_presets_list():
    return {"presets": await list_presets(CHAT_ID)}


@app.post("/api/presets")
async def api_presets_save(payload: PresetSaveIn):
    await save_preset(CHAT_ID, payload.name, payload.model_dump())
    return {"ok": True}


@app.get("/api/presets/{name}")
async def api_presets_load(name: str):
    data = await load_preset(CHAT_ID, name)
    if not data:
        return {"ok": False, "error": "Preset not found"}
    return {"ok": True, "preset": data}


@app.delete("/api/presets/{name}")
async def api_presets_delete(name: str):
    ok = await delete_preset(CHAT_ID, name)
    return {"ok": ok}


@app.post("/api/queries/set")
async def api_queries_set(payload: QueriesSetIn):
    n = await set_queries(CHAT_ID, payload.queries)
    return {"ok": True, "count": n}
"""
        # append at end
        t = t.rstrip() + "\n\n" + endpoints.lstrip()

    # replace any hardcoded chat id 1 with CHAT_ID in existing endpoints (safe)
    t = re.sub(r"\bget_settings\(\s*1\s*\)", "get_settings(CHAT_ID)", t)
    t = re.sub(r"\bset_settings\(\s*1\s*,", "set_settings(CHAT_ID),", t)  # may not match; harmless
    t = re.sub(r"\bget_queries\(\s*1\s*\)", "get_queries(CHAT_ID)", t)
    t = re.sub(r"\badd_query\(\s*1\s*,", "add_query(CHAT_ID),", t)
    t = re.sub(r"\bdel_query\(\s*1\s*,", "del_query(CHAT_ID),", t)

    write(p, t)

def patch_html():
    p = FILES["html"]
    t = read(p)

    # add controls in topbar actions
    if 'id="view_mode"' not in t:
        t = t.replace(
            '<button class="btn ghost" id="reload_btn">Reload</button>',
            '<button class="btn ghost" id="reload_btn">Reload</button>\n'
            '\n'
            '<select id="view_mode" class="btn">\n'
            '  <option value="detailed">View: Detailed</option>\n'
            '  <option value="compact">View: Compact</option>\n'
            '</select>\n'
            '\n'
            '<select id="sort_key" class="btn">\n'
            '  <option value="ratio">Sort: ratio</option>\n'
            '  <option value="viewsPerDay">Sort: views/day</option>\n'
            '  <option value="ageDays">Sort: ageDays</option>\n'
            '  <option value="subs">Sort: subs</option>\n'
            '  <option value="views">Sort: views</option>\n'
            '</select>\n'
            '\n'
            '<button class="btn" id="sort_dir">DESC</button>\n'
            '<button class="btn" id="copy_links_btn">Copy links</button>\n'
            '<button class="btn" id="export_csv_btn">Export CSV</button>\n'
            '\n'
            '<select id="preset_select" class="btn"><option value="">Presets</option></select>\n'
            '<button class="btn" id="save_preset_btn">Save preset</button>\n'
            '<button class="btn" id="delete_preset_btn">Delete preset</button>'
        )

    # add CSS if missing
    if ".hitGrid" not in t:
        css = """
    /* Results layout */
    .hitGrid{
      display:grid;
      grid-template-columns: 180px 1fr;
      gap: 12px;
      align-items: start;
    }
    @media (max-width: 720px){
      .hitGrid{ grid-template-columns: 1fr; }
    }
    .thumb{
      display:block;
      border-radius: 14px;
      overflow:hidden;
      border: 1px solid var(--stroke);
      background: rgba(0,0,0,.10);
    }
    .thumb img{
      display:block;
      width:100%;
      height:auto;
    }
    .metaList{
      margin: 10px 0 0;
      padding-left: 18px;
      color: var(--muted);
      font-size: 12px;
    }
    .metaList li{ margin: 6px 0; }
    .metaList b{ color: var(--text); font-weight: 600; }
"""
        t = t.replace("</style>", css + "\n</style>")

    write(p, t)

def patch_js():
    p = FILES["js"]
    t = read(p)

    # add UI state + helpers if missing
    if "let UI_STATE" not in t:
        t = (
            "let LAST_HITS = [];\n"
            "let UI_STATE = { viewMode: 'detailed', sortKey: 'ratio', sortDir: 'desc' };\n\n"
            "function setRunStatus(msg, isError=false){\n"
            "  const el = document.getElementById('run_status');\n"
            "  if (!el) return;\n"
            "  el.textContent = msg;\n"
            "  el.classList.toggle('error', !!isError);\n"
            "}\n\n"
        ) + t

    if "function sortHits(" not in t:
        t += """
function sortHits(hits) {
  const key = UI_STATE.sortKey;
  const dir = UI_STATE.sortDir === "asc" ? 1 : -1;
  const arr = [...(hits || [])];
  arr.sort((a, b) => {
    const av = Number(a?.[key] ?? 0);
    const bv = Number(b?.[key] ?? 0);
    if (av < bv) return -1 * dir;
    if (av > bv) return  1 * dir;
    return 0;
  });
  return arr;
}
""".lstrip()

    # replace renderHits body if exists, else add
    render_impl = r"""
function renderHits(hits) {
  const el = document.getElementById("hits");
  if (!el) return;
  el.innerHTML = "";

  const sorted = sortHits(hits);
  if (!sorted.length) {
    el.innerHTML = "<div class='help'>Ничего не найдено по текущим фильтрам.</div>";
    return;
  }

  for (const h of sorted) {
    const div = document.createElement("div");
    div.className = "hit";

    const thumb = h.thumb
      ? `<a class="thumb" href="${h.url}" target="_blank" rel="noopener"><img src="${h.thumb}" alt="thumbnail"></a>`
      : "";

    if (UI_STATE.viewMode === "compact") {
      div.innerHTML = `
        <div class="hitGrid">
          ${thumb}
          <div class="hitBody">
            <div class="t"><a href="${h.url}" target="_blank" rel="noopener">${h.title}</a></div>
            <div class="pillrow">
              <span class="pill">${h.channel || "—"}</span>
              <span class="pill">ratio ${Number(h.ratio).toFixed(2)}×</span>
              <span class="pill">${Number(h.viewsPerDay || 0).toFixed(0)} views/day</span>
              <span class="pill">${h.minutes} min</span>
              <span class="pill">${h.ageDays}d</span>
            </div>
            <div class="openRow"><a class="openLink" href="${h.url}" target="_blank" rel="noopener">Open video →</a></div>
          </div>
        </div>
      `;
    } else {
      div.innerHTML = `
        <div class="hitGrid">
          ${thumb}
          <div class="hitBody">
            <div class="t"><a href="${h.url}" target="_blank" rel="noopener">${h.title}</a></div>
            <ul class="metaList">
              <li><b>Channel:</b> ${h.channel || "—"}</li>
              <li><b>Subs:</b> ${Number(h.subs).toLocaleString()}</li>
              <li><b>Views:</b> ${Number(h.views).toLocaleString()}</li>
              <li><b>Views/day:</b> ${Number(h.viewsPerDay || 0).toFixed(0)}</li>
              <li><b>Ratio:</b> ${Number(h.ratio).toFixed(2)}×</li>
              <li><b>Duration:</b> ${h.minutes} min</li>
              <li><b>Age:</b> ${h.ageDays}d</li>
              <li><b>Published:</b> ${h.publishedAt || "—"}</li>
            </ul>
            <div class="openRow"><a class="openLink" href="${h.url}" target="_blank" rel="noopener">Open video →</a></div>
          </div>
        </div>
      `;
    }

    el.appendChild(div);
  }
}
""".strip()

    if "function renderHits(" in t:
        t = re.sub(r"function renderHits\([\s\S]*?\n\}", render_impl, t, count=1)
    else:
        t += "\n\n" + render_impl + "\n"

    # presets helpers
    if "async function refreshPresets" not in t:
        t += """
async function refreshPresets() {
  const res = await fetch("/api/presets");
  const data = await res.json();
  const sel = document.getElementById("preset_select");
  if (!sel) return;
  sel.innerHTML = `<option value="">Presets</option>`;
  for (const p of (data.presets || [])) {
    const opt = document.createElement("option");
    opt.value = p.name;
    opt.textContent = p.name;
    sel.appendChild(opt);
  }
}

async function applyPreset(preset) {
  if (preset.ui) {
    UI_STATE.viewMode = preset.ui.viewMode || UI_STATE.viewMode;
    UI_STATE.sortKey  = preset.ui.sortKey  || UI_STATE.sortKey;
    UI_STATE.sortDir  = preset.ui.sortDir  || UI_STATE.sortDir;

    const vm = document.getElementById("view_mode");
    const sk = document.getElementById("sort_key");
    const sd = document.getElementById("sort_dir");
    if (vm) vm.value = UI_STATE.viewMode;
    if (sk) sk.value = UI_STATE.sortKey;
    if (sd) sd.textContent = UI_STATE.sortDir.toUpperCase();
  }

  await fetch("/api/queries/set", {
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify({ queries: preset.queries || [] })
  });

  await fetch("/api/settings", {
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify(preset.settings || {})
  });

  if (typeof loadAll === "function") {
    await loadAll();
  } else {
    location.reload();
  }
}
""".lstrip()

    # Hook UI events: add at end of DOMContentLoaded if possible, else add a new listener.
    if "copy_links_btn" not in t or "export_csv_btn" not in t or "save_preset_btn" not in t:
        t += """
document.addEventListener("DOMContentLoaded", async () => {
  try { await refreshPresets(); } catch {}

  const vm = document.getElementById("view_mode");
  const sk = document.getElementById("sort_key");
  const sd = document.getElementById("sort_dir");
  if (vm) vm.addEventListener("change", (e) => { UI_STATE.viewMode = e.target.value; renderHits(LAST_HITS); });
  if (sk) sk.addEventListener("change", (e) => { UI_STATE.sortKey = e.target.value; renderHits(LAST_HITS); });
  if (sd) sd.addEventListener("click", () => {
    UI_STATE.sortDir = UI_STATE.sortDir === "desc" ? "asc" : "desc";
    sd.textContent = UI_STATE.sortDir.toUpperCase();
    renderHits(LAST_HITS);
  });

  const copyBtn = document.getElementById("copy_links_btn");
  if (copyBtn) copyBtn.addEventListener("click", async () => {
    const n = Math.min(25, (LAST_HITS || []).length);
    const links = sortHits(LAST_HITS).slice(0, n).map(x => x.url).join("\\n");
    try {
      await navigator.clipboard.writeText(links);
      setRunStatus(`Copied ${n} links`);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = links;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      setRunStatus(`Copied ${n} links`);
    }
  });

  const csvBtn = document.getElementById("export_csv_btn");
  if (csvBtn) csvBtn.addEventListener("click", () => {
    const rows = sortHits(LAST_HITS || []);
    const header = ["title","url","channel","publishedAt","subs","views","viewsPerDay","ratio","minutes","ageDays","thumb"];
    const esc = (v) => `"${String(v ?? "").replaceAll('"','""')}"`;
    const csv = [header.join(","), ...rows.map(r => header.map(k => esc(r[k])).join(","))].join("\\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `moviefinder_export_${new Date().toISOString().slice(0,10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setRunStatus("CSV exported");
  });

  const presetSel = document.getElementById("preset_select");
  if (presetSel) presetSel.addEventListener("change", async (e) => {
    const name = e.target.value;
    if (!name) return;
    const res = await fetch(`/api/presets/${encodeURIComponent(name)}`);
    const data = await res.json();
    if (!data.ok) return setRunStatus(data.error || "Preset load error", true);
    await applyPreset(data.preset);
    setRunStatus(`Preset loaded: ${name}`);
  });

  const savePresetBtn = document.getElementById("save_preset_btn");
  if (savePresetBtn) savePresetBtn.addEventListener("click", async () => {
    const name = prompt("Preset name:");
    if (!name) return;
    if (typeof collectSettings !== "function") return setRunStatus("collectSettings() not found", true);

    const settings = collectSettings();
    const queries = await fetch("/api/queries").then(r=>r.json()).then(d => d.queries || []);
    const payload = { name, settings, queries, ui: { ...UI_STATE } };

    await fetch("/api/presets", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify(payload)
    });

    await refreshPresets();
    presetSel.value = name;
    setRunStatus(`Preset saved: ${name}`);
  });

  const delPresetBtn = document.getElementById("delete_preset_btn");
  if (delPresetBtn) delPresetBtn.addEventListener("click", async () => {
    if (!presetSel) return;
    const name = presetSel.value;
    if (!name) return;
    if (!confirm(`Delete preset "${name}"?`)) return;
    await fetch(`/api/presets/${encodeURIComponent(name)}`, { method: "DELETE" });
    await refreshPresets();
    setRunStatus(`Preset deleted: ${name}`);
  });
});
""".lstrip()

    # Try to ensure LAST_HITS gets updated in run handler:
    # replace common patterns renderHits(data.hits) / renderHits(hits)
    t = re.sub(r"renderHits\(\s*data\.hits\s*\)", "LAST_HITS = data.hits || []; renderHits(LAST_HITS)", t)
    t = re.sub(r"renderHits\(\s*hits\s*\)", "LAST_HITS = hits || []; renderHits(LAST_HITS)", t)

    write(p, t)

def main():
    missing = [k for k,v in FILES.items() if not v.exists()]
    if missing:
        raise SystemExit(f"Missing files: {missing}")

    patch_db()
    patch_yt()
    patch_app()
    patch_html()
    patch_js()
    print("✅ UX upgrade applied. Restart server and refresh browser.")

if __name__ == "__main__":
    main()
