// MovieFinder UI (stable)

let LAST_HITS = [];
let UI_STATE = { viewMode: "detailed", sortKey: "ratio", sortDir: "desc" };

function $(id) { return document.getElementById(id); }

function setRunStatus(msg, isError = false) {
  const wrap = $("run_status");
  const inner = $("status");
  if (inner) inner.textContent = msg;
  else if (wrap) wrap.textContent = msg;
  if (wrap) wrap.classList.toggle("error", !!isError);
}

async function apiJson(url, opts = {}) {
  const r = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.error || `HTTP ${r.status}`);
  return data;
}

function linesToList(text) {
  return (text || "").split("\n").map(s => s.trim()).filter(Boolean);
}
function listToLines(arr) { return (arr || []).join("\n"); }

function setVal(id, v) {
  const el = $(id);
  if (!el) return;
  el.value = (v === null || v === undefined) ? "" : String(v);
}
function getVal(id) {
  const el = $(id);
  return el ? el.value : "";
}
function asBool(v) { return String(v) === "true"; }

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

function renderQueries(qs) {
  const ul = $("queries_list");
  if (!ul) return;
  ul.innerHTML = "";
  for (const q of (qs || [])) {
    const li = document.createElement("li");
    li.innerHTML = `
      <span>${q}</span>
      <button data-q="${q}" class="delq">Delete — удалить</button>
    `;
    ul.appendChild(li);
  }
  const bulk = $("queries_bulk");
  if (bulk) bulk.value = (qs || []).join("\n");
}

function renderHits(hits) {
  const el = $("hits");
  if (!el) return;
  el.innerHTML = "";

  const sorted = sortHits(hits || []);
  if (!sorted.length) {
    el.innerHTML = "<div class='help'>Ничего не найдено по текущим фильтрам.</div>";
    return;
  }

  const fmtNum = (n) => {
    const x = Number(n);
    if (!Number.isFinite(x)) return "—";
    return x.toLocaleString("en-US");
  };

  const esc = (s) => String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");

  for (const h of sorted) {
    const div = document.createElement("div");
    div.className = "hit";

    const thumb = h.thumb
      ? `<a class="thumb" href="${h.url}" target="_blank" rel="noopener">
           <img src="${h.thumb}" alt="thumbnail">
         </a>`
      : `<div class="thumb"></div>`;

    const pubISO = String(h.publishedAt || "").slice(0, 10); // YYYY-MM-DD
    const ageDays = (h.ageDays ?? "—");
    const ratio = Number(h.ratio || 0).toFixed(2);

    if (UI_STATE.viewMode === "compact") {
      div.innerHTML = `
        <div class="hitGrid">
          ${thumb}
          <div class="hitBody">
            <div class="t">
              <a href="${h.url}" target="_blank" rel="noopener">${esc(h.title || "—")}</a>
            </div>

            <div class="pillrow">
              <span class="pill">${esc(h.channel || "—")}</span>
              <span class="pill">ratio ${ratio}×</span>
              <span class="pill">${fmtNum(h.viewsPerDay)} views/day</span>
              <span class="pill">${fmtNum(h.subs)} subs</span>
              <span class="pill">${fmtNum(h.views)} views</span>
              <span class="pill">${h.minutes ?? "—"} min</span>
              <span class="pill">${ageDays}d</span>
              <span class="pill">${pubISO || "—"}</span>
            </div>

            <div class="openRow">
              <a class="openLink" href="${h.url}" target="_blank" rel="noopener">Open video →</a>
            </div>
          </div>
        </div>
      `;
    } else {
      // Detailed — строго по твоей структуре, в столбик
      div.innerHTML = `
        <div class="hitGrid">
          ${thumb}
          <div class="hitBody">
            <ul class="metaList">
              <li><b>Название ролика:</b> <a href="${h.url}" target="_blank" rel="noopener">${esc(h.title || "—")}</a></li>
              <li><b>Канал:</b> ${esc(h.channel || "—")}</li>
              <li><b>Подписчиков:</b> ${fmtNum(h.subs)}</li>
              <li><b>Просмотров:</b> ${fmtNum(h.views)}</li>
              <li><b>Опубликовано:</b> ${ageDays} дней назад (${pubISO || "—"})</li>
              <li><b>Соотношение просмотров к подпискам:</b> ${ratio}×</li>
            </ul>

            <div class="pillrow" style="margin-top:10px;">
              <span class="pill">ratio ${ratio}×</span>
              <span class="pill">${fmtNum(h.viewsPerDay)} views/day</span>
              <span class="pill">${h.minutes ?? "—"} min</span>
              <span class="pill">${ageDays}d</span>
            </div>

            <div class="openRow" style="margin-top:10px;">
              <a class="openLink" href="${h.url}" target="_blank" rel="noopener">Open video →</a>
            </div>
          </div>
        </div>
      `;
    }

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

  setVal("subs_5k_50k_ratio_thr", s.subs_5k_50k_ratio_thr);
  setVal("subs_100k_plus_ratio_thr", s.subs_100k_plus_ratio_thr);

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

    subs_5k_50k_ratio_thr: Number(getVal("subs_5k_50k_ratio_thr")),
    subs_100k_plus_ratio_thr: Number(getVal("subs_100k_plus_ratio_thr")),

    max_final_results: Number(getVal("max_final_results")),
    scoring_mode: getVal("scoring_mode"),
  };
}

async function refreshPresets() {
  const data = await apiJson("/api/presets");
  const sel = $("preset_select");
  if (!sel) return;
  sel.innerHTML = `<option value="">Select preset — выбрать пресет</option>`;
  for (const p of (data.presets || [])) {
    const opt = document.createElement("option");
    opt.value = p.name;
    opt.textContent = p.name;
    sel.appendChild(opt);
  }
}

async function loadState() {
  setRunStatus("Loading…");
  const data = await apiJson("/api/state");
  renderQueries(data.queries || []);
  fillSettings(data.settings || {});
  await refreshPresets().catch(() => {});
  setRunStatus("Ready");
}

async function doRun() {
  try {
    setRunStatus("Running…");
    const data = await apiJson("/api/run", { method: "POST" });
    LAST_HITS = data.hits || [];
    renderHits(LAST_HITS);
    setRunStatus(`Done: ${LAST_HITS.length} results`);
  } catch (e) {
    console.error(e);
    setRunStatus(`Error: ${e.message || e}`, true);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const runBtn = $("run_btn");
  if (runBtn) runBtn.addEventListener("click", (e) => { e.preventDefault(); doRun(); });

  const reloadBtn = $("reload_btn");
  if (reloadBtn) reloadBtn.addEventListener("click", (e) => { e.preventDefault(); loadState(); });

  const vm = $("view_mode");
  const sk = $("sort_key");
  const sd = $("sort_dir");
  if (vm) vm.addEventListener("change", (e) => { UI_STATE.viewMode = e.target.value; renderHits(LAST_HITS); });
  if (sk) sk.addEventListener("change", (e) => { UI_STATE.sortKey = e.target.value; renderHits(LAST_HITS); });
  if (sd) sd.addEventListener("click", (e) => {
    e.preventDefault();
    UI_STATE.sortDir = UI_STATE.sortDir === "desc" ? "asc" : "desc";
    sd.textContent = UI_STATE.sortDir.toUpperCase();
    renderHits(LAST_HITS);
  });

  const addBtn = $("add_query_btn");
  if (addBtn) addBtn.addEventListener("click", async () => {
    const input = $("query_input");
    const q = (input?.value || "").trim();
    if (!q) return;
    await apiJson("/api/queries", { method: "POST", body: JSON.stringify({ query: q }) });
    if (input) input.value = "";
    await loadState();
  });

  document.addEventListener("click", async (e) => {
    const t = e.target;
    if (t && t.classList && t.classList.contains("delq")) {
      const q = t.getAttribute("data-q");
      if (!q) return;
      await apiJson(`/api/queries?q=${encodeURIComponent(q)}`, { method: "DELETE" });
      await loadState();
    }
  });

  const bulkBtn = $("apply_queries_bulk_btn");
  if (bulkBtn) bulkBtn.addEventListener("click", async () => {
    const bulk = $("queries_bulk");
    const qs = linesToList(bulk?.value || "");
    await apiJson("/api/queries/set", { method: "POST", body: JSON.stringify({ queries: qs }) });
    await loadState();
  });

  const saveSettingsBtn = $("save_settings_btn");
  if (saveSettingsBtn) saveSettingsBtn.addEventListener("click", async () => {
    const payload = collectSettings();
    await apiJson("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
    setRunStatus("Settings saved ✅");
  });

  const presetSel = $("preset_select");
  const presetName = $("preset_name");

  const savePresetBtn = $("save_preset_btn");
  if (savePresetBtn) savePresetBtn.addEventListener("click", async () => {
    const name = (presetName?.value || "").trim();
    if (!name) return setRunStatus("Preset name is empty", true);
    const st = await apiJson("/api/state");
    const payload = {
      name,
      settings: st.settings || {},
      queries: st.queries || [],
      ui: { ...UI_STATE },
    };
    await apiJson("/api/presets", { method: "POST", body: JSON.stringify(payload) });
    await refreshPresets();
    if (presetSel) presetSel.value = name;
    setRunStatus(`Preset saved: ${name}`);
  });

  const loadPresetBtn = $("load_preset_btn");
  if (loadPresetBtn) loadPresetBtn.addEventListener("click", async () => {
    const name = presetSel?.value || "";
    if (!name) return;
    const data = await apiJson(`/api/presets/${encodeURIComponent(name)}`);
    if (!data.ok) return setRunStatus(data.error || "Preset not found", true);

    const preset = data.preset || {};
    if (preset.ui) {
      UI_STATE = { ...UI_STATE, ...preset.ui };
      if (vm) vm.value = UI_STATE.viewMode;
      if (sk) sk.value = UI_STATE.sortKey;
      if (sd) sd.textContent = UI_STATE.sortDir.toUpperCase();
    }

    await apiJson("/api/settings", { method: "PUT", body: JSON.stringify(preset.settings || {}) });
    await apiJson("/api/queries/set", { method: "POST", body: JSON.stringify({ queries: preset.queries || [] }) });

    await loadState();
    setRunStatus(`Preset loaded: ${name}`);
  });

  const delPresetBtn = $("delete_preset_btn");
  if (delPresetBtn) delPresetBtn.addEventListener("click", async () => {
    const name = presetSel?.value || "";
    if (!name) return;
    if (!confirm(`Delete preset "${name}"?`)) return;
    await apiJson(`/api/presets/${encodeURIComponent(name)}`, { method: "DELETE" });
    await refreshPresets();
    setRunStatus(`Preset deleted: ${name}`);
  });

  const copyBtn = $("copy_links_btn");
  if (copyBtn) copyBtn.addEventListener("click", async () => {
    const n = Math.min(25, (LAST_HITS || []).length);
    const links = sortHits(LAST_HITS).slice(0, n).map(x => x.url).join("\n");
    await navigator.clipboard.writeText(links);
    setRunStatus(`Copied ${n} links`);
  });

  const csvBtn = $("export_csv_btn");
  if (csvBtn) csvBtn.addEventListener("click", () => {
    const rows = sortHits(LAST_HITS || []);
    const header = ["title","url","channel","publishedAt","subs","views","viewsPerDay","ratio","minutes","ageDays","thumb"];
    const escCSV = (v) => `"${String(v ?? "").replaceAll('"','""')}"`;
    const csv = [header.join(","), ...rows.map(r => header.map(k => escCSV(r[k])).join(","))].join("\n");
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

  await loadState();
});
