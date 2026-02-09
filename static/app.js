async function json(url, opts = {}) {
  const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

function asBool(v) { return String(v) === "true"; }

function linesToList(text) {
  return (text || "").split("\n").map(s => s.trim()).filter(Boolean);
}

function listToLines(arr) {
  return (arr || []).join("\n");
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

  if (!hits?.length) {
    el.innerHTML = "<div class='help'>Ничего не найдено по текущим фильтрам.</div>";
    return;
  }

  for (const h of hits) {
    const div = document.createElement("div");
    div.className = "hit";

    const thumb = h.thumb
      ? `<a class="thumb" href="${h.url}" target="_blank" rel="noopener">
           <img src="${h.thumb}" alt="thumbnail">
         </a>`
      : "";

    div.innerHTML = `
      <div class="hitGrid">
        ${thumb}
        <div class="hitBody">
          <div class="t"><a href="${h.url}" target="_blank" rel="noopener">${h.title}</a></div>

          <ul class="metaList">
            <li><b>Channel:</b> ${h.channel || "—"}</li>
            <li><b>Subs:</b> ${Number(h.subs).toLocaleString()}</li>
            <li><b>Views:</b> ${Number(h.views).toLocaleString()}</li>
            <li><b>Ratio:</b> ${Number(h.ratio).toFixed(2)}×</li>
            <li><b>Duration:</b> ${h.minutes} min</li>
            <li><b>Age:</b> ${h.ageDays}d</li>
            <li><b>Published:</b> ${h.publishedAt || "—"}</li>
          </ul>

          <div class="openRow">
            <a class="openLink" href="${h.url}" target="_blank" rel="noopener">Open video →</a>
          </div>
        </div>
      </div>
    `;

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
