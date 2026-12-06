# ============================================================
# STATE — État global du bot (utilisateurs connus, usage des commandes)
# ============================================================
# Persisté entre redémarrages (#57) : main.py branche une PicklePersistence
# sur l'Application, et post_init appelle bind(app.bot_data). Les données
# vivent alors dans bot_data, sauvegardé périodiquement et à l'arrêt.
# Avant bind() (tests, démarrage), un dict local sert de repli.

import time
from collections import Counter

BOT_START_TS = time.time()

_store: dict = {}

def bind(bot_data: dict) -> None:
    """Branche l'état sur bot_data (persisté) ; reprend ce qui était déjà en mémoire."""
    global _store
    known = bot_data.setdefault("known_users", set())
    known.update(_store.get("known_users", ()))
    cmds = bot_data.setdefault("commands", Counter())
    cmds.update(_store.get("commands", Counter()))
    bot_data.setdefault("tracking_since", time.time())
    _store = bot_data

def _known() -> set:
    return _store.setdefault("known_users", set())

def add_user(user_id: int):
    """Enregistre un utilisateur connu."""
    _known().add(user_id)

def remove_user(user_id: int):
    """Oublie un utilisateur (ex. il a bloqué le bot)."""
    _known().discard(user_id)

def get_known_users() -> set[int]:
    """Retourne l'ensemble des utilisateurs connus."""
    return _known()

def tracking_since() -> float:
    """Horodatage du début du suivi persistant (ou du démarrage si non branché)."""
    return _store.get("tracking_since", BOT_START_TS)

def track_command(text: str | None) -> str | None:
    """Compte la commande d'un message (« /sport@MonBot gb » → « sport »). Retourne son nom."""
    if not text or not text.startswith("/"):
        return None
    cmd = text[1:].split(maxsplit=1)[0].split("@", 1)[0].lower() if len(text) > 1 else ""
    if not cmd:
        return None
    _store.setdefault("commands", Counter())[cmd] += 1
    return cmd

def get_top_commands(n: int = 10) -> list[tuple[str, int]]:
    """Les n commandes les plus utilisées depuis le début du suivi."""
    return _store.get("commands", Counter()).most_common(n)

def reset_known_users():
    """Réinitialise l'état (tests)."""
    global _store
    _store = {}
