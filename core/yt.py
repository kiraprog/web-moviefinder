import re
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
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", dur or "")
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
            thumbs = (sn.get("thumbnails") or {})
            thumb = (
                (thumbs.get("maxres") or {}).get("url")
                or (thumbs.get("standard") or {}).get("url")
                or (thumbs.get("high") or {}).get("url")
                or (thumbs.get("medium") or {}).get("url")
                or (thumbs.get("default") or {}).get("url")
            )

            hits.append({
                "video_id": vid,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "title": title,
                "channel": sn.get("channelTitle", ""),
                "publishedAt": sn.get("publishedAt", ""),
                "thumb": thumb,
                "subs": subs,
                "views": views,
                "ratio": ratio,
                "viewsPerDay": views_per_day,
                "ageDays": age_days,
                "minutes": int(duration_sec // 60),
            })


        score_sort(hits, s.scoring_mode)
        dbg["near_misses"].sort(key=lambda x: x["ratio"], reverse=True)
        hits = hits[: s.max_final_results]
        return hits, dbg
