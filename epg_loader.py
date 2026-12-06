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
from io import BytesIO
from collections import defaultdict
import xml.etree.ElementTree as ET

from config import EPG_SOURCES, CACHE_TTL
from logger_utils import logger
from admin_notify import notify_admin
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

# ── Empreinte mémoire ─────────────────────────────────────────────────────
# Le serveur de prod n'a que 885 Mo de RAM (sans swap). L'arbre XML complet
# pesait ~200 Mo pour FR et ~560 Mo pour GB : on ne garde que ce que le bot lit.
#   - programme : attributs start/stop/channel + title, desc, category,
#     episode-num (« S6 E5 », affiché depuis #110) ; new, live (direct) et icon ne servent
#     qu'en présence → conservés comme marqueurs vides.
#   - channel : display-name uniquement.
# Tout le reste (credits, actor, producer, date, URLs d'icônes, attributs lang,
# espaces d'indentation) est jeté pendant le parsing en flux.
_KEEP_TEXT   = {"title", "desc", "category", "episode-num"}
_KEEP_MARKER = {"new", "icon", "live"}

def _slim_programme(prog: ET.Element, pool: dict):
    markers = set()
    for child in list(prog):
        tag = child.tag
        if tag in _KEEP_TEXT:
            child.attrib.clear()
            child.tail = None
            if tag != "desc" and child.text:
                child.text = pool.setdefault(child.text, child.text)
        else:
            prog.remove(child)
            if tag in _KEEP_MARKER:
                markers.add(tag)
    for tag in markers:
        ET.SubElement(prog, tag)
    for k, v in prog.attrib.items():
        prog.attrib[k] = pool.setdefault(v, v)
    prog.text = prog.tail = None

def _slim_channel(ch: ET.Element):
    """Ne garde que le premier display-name (celui que lit findtext)."""
    first = ch.find("display-name")
    for child in list(ch):
        if child is first:
            child.attrib.clear()
            child.tail = None
        else:
            ch.remove(child)
    ch.text = ch.tail = None

def _parse_and_index(content: bytes) -> dict:
    """Décompresse, parse (en flux, arbre allégé) et indexe un EPG.

    Bloquant : à exécuter dans un thread. Le XML décompressé n'est jamais
    entièrement en mémoire : il est lu en flux depuis le gzip.
    """
    pool    = {}          # chaînes répétées partagées (horodatages, ids, catégories…)
    idx     = defaultdict(list)
    titles  = set()
    nb_prog = 0
    root    = None
    gz      = gzip.GzipFile(fileobj=BytesIO(content))
    for event, elem in ET.iterparse(gz, events=("start", "end")):
        if event == "start":
            if root is None:
                root = elem
            continue
        if elem.tag == "programme":
            _slim_programme(elem, pool)
            nb_prog += 1
            idx[elem.get("channel", "")].append(elem)
            titles.add(clean_title(elem.findtext("title", default="")))
            # Préchauffe le cache de parse_xmltv_time : les requêtes ne paient plus le parsing.
            for attr in ("start", "stop"):
                s = elem.get(attr)
                if s:
                    try:
                        parse_xmltv_time(s)
                    except ValueError:
                        pass
        elif elem.tag == "channel":
            _slim_channel(elem)
    if root is None:
        raise ET.ParseError("EPG vide")
    root.text = None
    channels = {
        ch.get("id", ""): ch.findtext("display-name", default=ch.get("id", ""))
        for ch in root.iter("channel")
    }
    return {
        "tree": root, "channels": channels, "index": dict(idx),
        "nb_prog": nb_prog, "size": gz.tell(), "titles": titles,
    }

def _release_memory():
    """Rend au système la mémoire libérée par l'ancien EPG (glibc ne le fait pas seul)."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass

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
        garde = "ancien EPG conservé" if _cache[country]["tree"] is not None else "aucun EPG en cache"
        await notify_admin(
            f"epg:{country}",
            f"⚠️ EPG {country.upper()} : échec du chargement ({garde}).\n"
            f"{type(e).__name__}: {str(e)[:300]}",
        )
        raise
    if _last_fail[country]:
        _last_fail[country] = 0.0
        await notify_admin(f"epg-ok:{country}", f"✅ EPG {country.upper()} : chargement rétabli.")
    entry = _cache[country]
    if entry["tree"] is not None:
        _cache_prev[country]["titles"] = entry["titles"]
    new_entry["loaded_at"] = time.time()
    entry.update(new_entry)
    # L'ancien arbre est libéré par comptage de références (pas de cycles dans
    # ElementTree) : pas besoin de gc.collect(), qui bloquerait la boucle.
    del content
    _release_memory()
    logger.info(
        f"EPG {country.upper()} chargé : {entry['nb_prog']} programmes, "
        f"{len(entry['channels'])} chaînes en {time.monotonic() - t0:.1f}s."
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

# Pays préchargés au démarrage. GB (3× plus gros que FR) reste chargé à la
# demande : le serveur de prod n'a que 885 Mo de RAM, sans swap. Depuis l'arbre
# allégé (1.12.2), FR + GB tiennent (~250 Mo, ~430 Mo au pic d'un rechargement),
# mais inutile de payer GB tant que personne ne le demande.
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
