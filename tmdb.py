# ============================================================
# TMDB — Enrichissement des films (note, année, synopsis) (#62)
# ============================================================
# Optionnel : actif seulement si TMDB_API_KEY est défini (clé v3, ou jeton
# v4 « Read Access Token »). Sans clé, enrich() ne fait rien.
# - Un appel /search/movie par titre, en parallèle (MAX_CONCURRENCY), avec un
#   budget de temps global (BUDGET) : au pire, les films restent sans note.
# - Correspondance prudente : titre (ou titre original) très proche, et
#   seuil MIN_RATIO → plutôt pas de note qu'un mauvais film.
# - Cache mémoire par titre (TTL CACHE_TTL), échecs compris.
# - Seuls des titres de programmes TV sont envoyés à TMDB.

import asyncio
import difflib
import os
import re
import time

from logger_utils import logger
from utils import _strip_accents

API_URL         = "https://api.themoviedb.org/3/search/movie"
MAX_CONCURRENCY = 5
BUDGET          = 8.0
CACHE_TTL       = 7 * 86400
CACHE_MAX       = 3000
MIN_RATIO       = 0.85
SHORT_DESC      = 80

_cache: dict[tuple[str, str], tuple[float, dict | None]] = {}

def api_key() -> str:
    return os.getenv("TMDB_API_KEY", "").strip()

def enabled() -> bool:
    return bool(api_key())

def _norm(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _strip_accents(title.lower()))

def best_match(title: str, year: int | None, candidates: list[dict]) -> dict | None:
    want = _norm(title)
    best, best_score = None, 0.0
    for c in candidates[:10]:
        c_year = int(c["release_date"][:4]) if (c.get("release_date") or "")[:4].isdigit() else None
        if year and c_year and abs(c_year - year) > 1:
            continue
        score = max(difflib.SequenceMatcher(None, want, _norm(c.get(k) or "")).ratio()
                    for k in ("title", "original_title"))
        if score > best_score:
            best, best_score = c, score
    if best is None or best_score < MIN_RATIO:
        return None
    return {
        "note":  round(float(best.get("vote_average") or 0), 1) if (best.get("vote_count") or 0) >= 20 else None,
        "annee": int(best["release_date"][:4]) if (best.get("release_date") or "")[:4].isdigit() else None,
        "synopsis": (best.get("overview") or "").strip(),
    }

async def _search(client, title: str, language: str, year: int | None = None) -> dict | None:
    key    = api_key()
    params = {"query": title, "language": language, "include_adult": "false"}
    headers = {}
    if key.startswith("eyJ"):                  # jeton v4
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    if year:
        params["year"] = str(year)
    r = await client.get(API_URL, params=params, headers=headers)
    r.raise_for_status()
    results = r.json().get("results") or []
    return best_match(title, year, results)

async def lookup_many(titles: list[str], language: str = "fr-FR", client=None) -> dict[str, dict | None]:
    """{titre → infos TMDB ou None} pour des titres EPG ; cache, parallélisme et budget."""
    import httpx
    now, out, todo = time.time(), {}, []
    for t in dict.fromkeys(titles):
        hit = _cache.get((language, _norm(t)))
        if hit and now - hit[0] < CACHE_TTL:
            out[t] = hit[1]
        else:
            todo.append(t)
    if not todo:
        return out
    sem = asyncio.Semaphore(MAX_CONCURRENCY)
    own = client is None
    client = client or httpx.AsyncClient(timeout=5)

    async def one(t):
        async with sem:
            try:
                # Titre exact : les titres EPG ne portent pas d'année (vérifié sur
                # les EPG réels) et en extraire une ferait prendre « Blade Runner
                # 2049 » pour « Blade Runner ».
                info = await _search(client, t, language)
            except Exception as e:
                logger.warning(f"TMDB : échec pour un titre ({type(e).__name__})")
                return                          # pas mis en cache : nouvel essai plus tard
            out[t] = info
            if len(_cache) >= CACHE_MAX:
                _cache.pop(next(iter(_cache)))
            _cache[(language, _norm(t))] = (time.time(), info)

    try:
        await asyncio.wait_for(asyncio.gather(*(one(t) for t in todo)), timeout=BUDGET)
    except asyncio.TimeoutError:
        logger.warning("TMDB : budget de temps dépassé, films partiellement enrichis")
    finally:
        if own:
            await client.aclose()
    return out

async def enrich(results: list[dict], country: str = "fr") -> None:
    """Ajoute note/année aux résultats (films) et remplace un synopsis EPG absent ou court."""
    if not enabled() or not results:
        return
    infos = await lookup_many([r["title"] for r in results], "fr-FR" if country == "fr" else "en-GB")
    for r in results:
        info = infos.get(r["title"])
        if not info:
            continue
        r["tmdb"] = info
        if info["synopsis"] and len(r.get("desc") or "") < SHORT_DESC:
            r["desc"] = info["synopsis"][:300] + ("…" if len(info["synopsis"]) > 300 else "")

def tmdb_tag(r: dict) -> str:
    """« · ⭐ 7.8 · 1994 » pour l'affichage ; "" sans données TMDB."""
    info = r.get("tmdb") or {}
    parts = []
    if info.get("note"):
        parts.append(f"⭐ {info['note']}")
    if info.get("annee"):
        parts.append(str(info["annee"]))
    return (" · " + " · ".join(parts)) if parts else ""
