# ============================================================
# PROGRAMMES — Lecture d'un <programme> EPG en résultat affichable
# ============================================================
# Point unique pour :
#   - lire les heures de début/fin (programmes mal formés ignorés) ;
#   - filtrer sur une fenêtre de temps ;
#   - construire le dict résultat commun à toutes les commandes
#     (titre, description, chaîne, badges 🆕 / 📡 / épisode…).
# Avant, ces ~15 lignes étaient recopiées une dizaine de fois, et chaque
# nouveau champ (live, episode…) devait être ajouté partout.

from datetime import datetime
from typing import Iterable, Iterator

from utils import (
    parse_xmltv_time, clean_title, clean_desc, clean_name, get_categories,
    duree_str, episode_label,
)

def prog_times(prog) -> tuple[datetime, datetime] | None:
    """(début, fin) en UTC, ou None si les horaires sont absents ou invalides."""
    try:
        return parse_xmltv_time(prog.get("start", "")), parse_xmltv_time(prog.get("stop", ""))
    except (ValueError, TypeError, AttributeError):
        return None

def in_window(progs: Iterable, start_utc: datetime, end_utc: datetime
              ) -> Iterator[tuple[object, datetime, datetime]]:
    """(prog, début, fin) des programmes qui commencent dans [start_utc, end_utc[."""
    for prog in progs:
        times = prog_times(prog)
        if times and start_utc <= times[0] < end_utc:
            yield prog, *times

def to_result(prog, start: datetime, stop: datetime, channels: dict,
              title: str | None = None, desc: str | None = None, **extra) -> dict:
    """Dict résultat standard d'un programme.

    `title` / `desc` : déjà lus par l'appelant (pour un filtre), sinon lus ici.
    `extra` : champs propres à une commande (placeholder, duree_reste…).
    """
    cid   = prog.get("channel", "")
    title = clean_title(prog.findtext("title", default="Inconnu")) if title is None else title
    desc  = (prog.findtext("desc") or "") if desc is None else desc
    return {
        "start": start, "stop": stop, "title": title,
        "desc": clean_desc(desc, title),
        "channel": clean_name(channels.get(cid, cid)), "ch_id": cid,
        "cats": get_categories(prog), "duree": duree_str(start, stop),
        "new": prog.find("new") is not None,
        "live": prog.find("live") is not None,
        "episode": episode_label(prog),
        **extra,
    }
