# ============================================================
# EPG_LOADER — Chargement et gestion du cache EPG
# ============================================================
# - Téléchargement async (httpx), décompression + parsing + indexation dans
#   un thread (asyncio.to_thread) : la boucle d'événements n'est jamais bloquée.
# - Un verrou par pays : N requêtes simultanées → un seul téléchargement.
# - Cache expiré : l'ancien EPG est servi immédiatement pendant que le nouveau
#   se charge en arrière-plan ; en cas d'échec, l'ancien EPG est conservé.

import asyncio
import gzip
import time
from collections import defaultdict
import xml.etree.ElementTree as ET

from config import EPG_SOURCES, CACHE_TTL
from logger_utils import logger
from utils import clean_title, parse_xmltv_time

# Délai minimal entre deux tentatives de rechargement en arrière-plan après un échec.
RETRY_DELAY = 300

def _empty_entry() -> dict:
    return {
        "tree": None, "loaded_at": 0, "channels": {}, "index": {},
        "nb_prog": 0, "size": 0, "titles": set(),
    }

_cache = {country: _empty_entry() for country in EPG_SOURCES}
_cache_prev = {country: {"titles": set()} for country in EPG_SOURCES}
_locks      = {country: asyncio.Lock() for country in EPG_SOURCES}
_last_fail  = {country: 0.0 for country in EPG_SOURCES}
_bg_tasks: dict[str, asyncio.Task] = {}

def _parse_and_index(content: bytes) -> dict:
    """Décompresse, parse et indexe un EPG. Bloquant : à exécuter dans un thread."""
    raw      = gzip.decompress(content)
    root     = ET.fromstring(raw)
    channels = {
        ch.get("id", ""): ch.findtext("display-name", default=ch.get("id", ""))
        for ch in root.iter("channel")
    }
    idx     = defaultdict(list)
    titles  = set()
    nb_prog = 0
    for prog in root.iter("programme"):
        nb_prog += 1
        idx[prog.get("channel", "")].append(prog)
        titles.add(clean_title(prog.findtext("title", default="")))
        # Préchauffe le cache de parse_xmltv_time : les requêtes ne paient plus le parsing.
        for attr in ("start", "stop"):
            s = prog.get(attr)
            if s:
                try:
                    parse_xmltv_time(s)
                except ValueError:
                    pass
    return {
        "tree": root, "channels": channels, "index": dict(idx),
        "nb_prog": nb_prog, "size": len(raw), "titles": titles,
    }

async def _download(country: str) -> bytes:
    import httpx
    async with httpx.AsyncClient(follow_redirects=True) as client:
        r = await client.get(EPG_SOURCES[country]["url"], timeout=30)
    r.raise_for_status()
    return r.content

async def _reload_locked(country: str):
    """Recharge l'EPG (verrou déjà pris). Le cache n'est remplacé qu'en cas de succès."""
    logger.info(f"Téléchargement EPG {country.upper()}…")
    t0 = time.monotonic()
    try:
        content   = await _download(country)
        new_entry = await asyncio.to_thread(_parse_and_index, content)
    except Exception as e:
        _last_fail[country] = time.time()
        logger.error(f"Échec chargement EPG {country.upper()} : {e}")
        raise
    entry = _cache[country]
    if entry["tree"] is not None:
        _cache_prev[country]["titles"] = entry["titles"]
    new_entry["loaded_at"] = time.time()
    entry.update(new_entry)
    logger.info(
        f"EPG {country.upper()} chargé : {new_entry['nb_prog']} programmes, "
        f"{len(new_entry['channels'])} chaînes en {time.monotonic() - t0:.1f}s."
    )

def _is_expired(entry: dict) -> bool:
    return (time.time() - entry["loaded_at"]) > CACHE_TTL

async def _background_refresh(country: str):
    try:
        async with _locks[country]:
            # Un autre appel a pu recharger pendant qu'on attendait le verrou.
            if _is_expired(_cache[country]):
                await _reload_locked(country)
    except Exception:
        pass  # déjà loggé ; l'ancien EPG reste servi

async def load_epg(country: str) -> ET.Element:
    """Retourne l'EPG d'un pays sans bloquer l'event loop.

    - Jamais chargé : attend le chargement (un seul pour toutes les requêtes concurrentes).
    - Expiré : renvoie tout de suite l'EPG en cache et le recharge en arrière-plan.
    """
    entry = _cache[country]
    if entry["tree"] is None:
        async with _locks[country]:
            if _cache[country]["tree"] is None:
                await _reload_locked(country)
        return _cache[country]["tree"]

    if _is_expired(entry) and time.time() - _last_fail[country] > RETRY_DELAY:
        task = _bg_tasks.get(country)
        if task is None or task.done():
            _bg_tasks[country] = asyncio.create_task(_background_refresh(country))
    return entry["tree"]

async def refresh_epg(country: str):
    """Force le rechargement. En cas d'échec, l'EPG en cache est conservé."""
    async with _locks[country]:
        await _reload_locked(country)

# Pays préchargés au démarrage. GB n'est volontairement pas préchargé : sur le
# serveur de prod (885 Mo de RAM, sans swap), FR + GB en mémoire déclenchent
# l'OOM killer. GB reste chargé à la demande, comme avant la v1.12.0.
PRELOAD_COUNTRIES = ("fr",)

async def preload_all():
    """Précharge les EPG de PRELOAD_COUNTRIES (au démarrage) : le premier utilisateur n'attend pas."""
    for country in PRELOAD_COUNTRIES:
        try:
            await load_epg(country)
        except Exception:
            pass  # déjà loggé ; nouvelle tentative à la prochaine demande

_preload_task: asyncio.Task | None = None

def start_preload() -> asyncio.Task:
    """Lance le préchargement en tâche de fond (référence gardée pour éviter le GC).

    Utilisé dans post_init plutôt que `Application.create_task`, qui avertit
    (PTBUserWarning) quand l'application n'est pas encore démarrée.
    """
    global _preload_task
    _preload_task = asyncio.get_running_loop().create_task(preload_all())
    return _preload_task

def get_cache(country: str = None):
    """Retourne le cache (ou tout le cache si country=None)."""
    return _cache[country] if country else _cache

def get_cache_prev(country: str = None):
    """Retourne le snapshot précédent du cache."""
    return _cache_prev[country] if country else _cache_prev

def reset_cache():
    """Réinitialise complètement le cache EPG."""
    for country in _cache:
        _cache[country] = _empty_entry()
        _cache_prev[country]["titles"] = set()
        _last_fail[country] = 0.0
        _locks[country] = asyncio.Lock()

def get_epg_channels(country: str) -> dict:
    """Retourne le dict {channel_id → display-name} du cache."""
    return _cache[country].get("channels", {})

def get_epg_index(country: str) -> dict:
    """Retourne l'index {channel_id → [programme_elem]} du cache."""
    return _cache[country].get("index", {})
