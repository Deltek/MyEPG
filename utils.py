# ============================================================
# UTILS — Fonctions utilitaires (parsing, nettoyage, etc.)
# ============================================================

import re
import unicodedata
from functools import lru_cache
from datetime import datetime, timedelta, timezone
import xml.etree.ElementTree as ET
from config import TZ_PARIS, _SPORT_TITLES_BLACKLIST, _NOUVEAUTES_BLACKLIST, _GENERIC_SPORT_WORDS, _EPG_PLACEHOLDER_DESCS

@lru_cache(maxsize=1 << 17)
def parse_xmltv_time(s: str) -> datetime:
    """Parse un timestamp XMLTV (format: YYYYMMDDHHMMSS +HHMM).

    Mémoïsé : les mêmes horodatages reviennent sur toutes les chaînes et à
    chaque requête ; le cache est préchauffé au chargement de l'EPG
    (epg_loader). Découpage manuel plutôt que strptime, nettement plus rapide.
    Les datetime renvoyés sont immuables, donc partageables sans risque.
    """
    dt_str, tz_str = s.strip().split(" ")
    if len(dt_str) != 14 or not dt_str.isdigit():
        raise ValueError(f"Horodatage XMLTV invalide : {s!r}")
    if len(tz_str) != 5 or tz_str[0] not in "+-" or not tz_str[1:].isdigit():
        raise ValueError(f"Fuseau XMLTV invalide : {s!r}")
    sign   = 1 if tz_str[0] == "+" else -1
    offset = timedelta(hours=int(tz_str[1:3]), minutes=int(tz_str[3:5]))
    return datetime(
        int(dt_str[0:4]), int(dt_str[4:6]), int(dt_str[6:8]),
        int(dt_str[8:10]), int(dt_str[10:12]), int(dt_str[12:14]),
        tzinfo=timezone(sign * offset),
    )

def now_paris() -> datetime:
    """Retourne l'heure actuelle à Paris."""
    return datetime.now(tz=TZ_PARIS)

def get_channels(root: ET.Element) -> dict:
    """Extrait le dictionnaire des chaînes (id -> display-name)."""
    return {
        ch.get("id", ""): ch.findtext("display-name", default=ch.get("id", ""))
        for ch in root.findall("channel")
    }

def clean_name(name: str) -> str:
    """Nettoie le nom d'une chaîne (supprime préfixe 'FR - ')."""
    return name.replace("FR - ", "").strip()

def clean_title(title: str) -> str:
    """Nettoie le titre d'un programme (supprime tags ᴺᵉʷ, ajoute espaces)."""
    title = title.replace(" ᴺᵉʷ", "").replace("ᴺᵉʷ", "").strip()
    return re.sub(r"(?<! )(\d{4})$", r" \1", title)

# ── Normalisation de texte (recherches, comparaisons) ──────────────────────
# Deux formes seulement, à utiliser partout :
#   normalize_text : « Équipe  de France » → « equipe de france » (mots gardés)
#   compact_text   : « Équipe de France ! » → « equipedefrance » (ni espaces ni ponctuation)

def strip_accents(s: str) -> str:
    """Supprime les accents d'une chaîne."""
    return ''.join(
        c for c in unicodedata.normalize('NFD', s)
        if unicodedata.category(c) != 'Mn'
    )

def normalize_text(s: str) -> str:
    """Minuscules, sans accents, espaces réduits."""
    return " ".join(strip_accents((s or "").lower()).split())

def compact_text(s: str) -> str:
    """Minuscules, sans accents, sans espaces ni ponctuation."""
    return re.sub(r"[^\w]", "", strip_accents((s or "").lower()))

_MD2_SPECIAL = re.compile(r'([_*\[\]()~`>#+\-=|{}.!\\])')

def sanitize_md(text: str) -> str:
    """Échappe les caractères spéciaux Telegram MarkdownV2."""
    return _MD2_SPECIAL.sub(r'\\\1', text)

# Noms français écrits en dur : strftime("%A %B") dépend de la locale du
# serveur, et fr_FR n'est pas installée en prod (dates affichées en anglais).
_JOURS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MOIS_FR  = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
             "août", "septembre", "octobre", "novembre", "décembre")

def jour_fr(dt: datetime) -> str:
    """« Vendredi 11 décembre » — indépendant de la locale du système."""
    return f"{_JOURS_FR[dt.weekday()].capitalize()} {dt.day} {_MOIS_FR[dt.month - 1]}"

def episode_label(prog_elem) -> str:
    """« S6 E5 » / « S3 » (balise <episode-num>) → « S6E5 » / « S3 » ; "" si absent (#110).

    Lettres et chiffres seulement : le résultat est inséré tel quel dans du MarkdownV2.
    """
    text = prog_elem.findtext("episode-num") if prog_elem is not None else None
    return re.sub(r"[^A-Za-z0-9]", "", text)[:12] if text else ""

def badges(prog: dict) -> str:
    """Badges affichés après un titre : 🆕 inédit, 📡 direct (balise XMLTV <live/>).

    📡 plutôt que 🔴, déjà utilisé pour « en cours ».
    """
    tags = f" · {prog['episode']}" if prog.get("episode") else ""
    if prog.get("new"):
        tags += " 🆕"
    if prog.get("live"):
        tags += " 📡 Direct"
    return tags

def truncate(text: str, max_len: int = 120) -> str:
    """Tronque un texte à une longueur maximale."""
    text = text.strip()
    if len(text) <= max_len:
        return text
    return text[:max_len].rsplit(' ', 1)[0].rstrip('.,;:') + "…"

def clean_desc(desc: str, title: str, max_len: int = 120) -> str:
    """Nettoie une description (supprime les doublons avec title, tronque)."""
    desc = desc.strip()
    if len(desc) < 15:
        return ""
    if desc.lower().startswith(title.lower()[:20]):
        return ""
    lines = desc.splitlines()
    if lines and compact_text(lines[-1]) == compact_text(title):
        lines = lines[:-1]
    desc = "\n".join(lines).strip()
    if len(desc) < 15:
        return ""
    return truncate(desc, max_len)

def get_categories(prog_elem) -> str:
    """Extrait les catégories d'un programme."""
    cats = [c.text for c in prog_elem.findall("category") if c.text]
    return " · ".join(cats) if cats else ""

def duree_str(start: datetime, stop: datetime) -> str:
    """Formate la durée entre deux datetimes."""
    mins = max(0, int((stop - start).total_seconds() // 60))
    return f"{mins // 60}h{mins % 60:02d}" if mins >= 60 else f"{mins}min"

# Blacklists normalisées (pré-calculées pour performance)
_BLACKLIST_NORMALIZED     = [strip_accents(b) for b in _SPORT_TITLES_BLACKLIST]
_NOUVEAUTES_BL_NORMALIZED = [strip_accents(b) for b in _NOUVEAUTES_BLACKLIST]

def is_sport_filler(title: str) -> bool:
    """Détecte si un titre est un filler sport."""
    t = strip_accents(title.lower().strip())
    return any(t.startswith(b) for b in _BLACKLIST_NORMALIZED)

def is_nouveautes_filler(title: str) -> bool:
    """Détecte si un titre est un filler (news, météo, etc.)."""
    t = strip_accents(title.lower().strip())
    return any(t.startswith(b) for b in _NOUVEAUTES_BL_NORMALIZED)

def is_epg_placeholder(title: str, desc: str) -> bool:
    """Détecte si un programme est un placeholder EPG."""
    if ":" in title:
        return False
    t = strip_accents(title.lower().strip())
    if t in _GENERIC_SPORT_WORDS:
        return True
    if desc:
        d = strip_accents(desc.lower())
        if any(d.startswith(p) for p in _EPG_PLACEHOLDER_DESCS):
            return True
    return False

_RE_EPISODE  = re.compile(r'\bS\d+\s*E\d+\b', re.IGNORECASE)
_RE_EPISODE2 = re.compile(r'\bsaison\s*\d+\b', re.IGNORECASE)

def _has_episode(prog_elem) -> bool:
    """Détecte si un programme contient des infos d'épisode."""
    if prog_elem.find("episode-num") is not None:
        return True
    title = prog_elem.findtext("title", default="")
    desc  = prog_elem.findtext("desc",  default="")
    return bool(
        _RE_EPISODE.search(title) or _RE_EPISODE.search(desc) or
        _RE_EPISODE2.search(title)
    )

def is_serie(prog_elem) -> bool:
    """Détecte si un programme est une série."""
    cats = [c.text.lower() for c in prog_elem.findall("category") if c.text]
    if any(k in c for c in cats for k in ("série", "serie", "feuilleton", "sitcom", "soap")):
        return True
    return _has_episode(prog_elem)

def is_sport(prog_elem) -> bool:
    """Détecte si un programme est du sport (par catégorie EPG)."""
    cats = [c.text.lower() for c in prog_elem.findall("category") if c.text]
    return any(
        "sport" in c or c in {
            "football", "rugby", "tennis", "cyclisme", "natation",
            "handball", "basketball", "volleyball", "golf", "boxe",
            "hockey", "motorsport", "athlétisme", "athletisme",
        }
        for c in cats
    )

def is_film(prog_elem) -> bool:
    """Détecte si un programme est un film."""
    cats = [c.text.lower() for c in prog_elem.findall("category") if c.text]
    if any("film" in c or "movie" in c or "cinéma" in c for c in cats):
        return True
    if _has_episode(prog_elem):
        return False
    start_str = prog_elem.get("start", "")
    stop_str  = prog_elem.get("stop",  "")
    if start_str and stop_str:
        try:
            start = parse_xmltv_time(start_str)
            stop  = parse_xmltv_time(stop_str)
            if int((stop - start).total_seconds() // 60) >= 75:
                return True
        except ValueError:
            pass
    return False

def get_ch_id_by_name(name: str) -> str | None:
    """Trouve le channel ID à partir du nom (aliases)."""
    from config import CH_ALIASES
    return CH_ALIASES.get(name.lower().strip())

def country_of(cid: str) -> str:
    """Pays d'un identifiant de chaîne EPG (« BBCOne.uk » → « gb », sinon « fr »)."""
    return "gb" if cid.endswith(".uk") else "fr"

def channel_suggestions(name: str, n: int = 5) -> list[str]:
    """Alias de chaînes proches d'un nom inconnu (fautes de frappe, début du nom)."""
    import difflib
    from config import CH_ALIASES
    nom = name.lower().strip()
    return (difflib.get_close_matches(nom, CH_ALIASES.keys(), n=n, cutoff=0.5)
            or [k for k in CH_ALIASES if k.startswith(nom[:2])][:n])
