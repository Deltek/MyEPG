# ============================================================
# ADMIN_NOTIFY — Messages privés à l'admin quand quelque chose casse (#113)
# ============================================================
# - Erreurs non gérées (error_handler) et échecs de chargement EPG.
# - Anti-spam : au plus un message par clé (type d'erreur + contexte) et par
#   THROTTLE secondes ; les occurrences étouffées sont comptées et annoncées
#   dans le message suivant.
# - Texte brut (pas de MarkdownV2 : un message d'exception contient souvent
#   des caractères réservés), tokens masqués, jamais de données utilisateur.
# - Ne lève jamais : une notification ratée ne doit pas créer d'autre erreur.

import time

from config import ADMIN_USER_ID
from logger_utils import logger, redact_tokens

THROTTLE   = 3600
MAX_LENGTH = 1000

_bot = None
_last_sent: dict[str, float] = {}
_suppressed: dict[str, int] = {}

def setup(bot) -> None:
    """Enregistre le bot utilisé pour notifier (appelé dans post_init)."""
    global _bot
    _bot = bot

def reset() -> None:
    """Remet l'état à zéro (tests)."""
    global _bot
    _bot = None
    _last_sent.clear()
    _suppressed.clear()

async def notify_admin(key: str, text: str) -> bool:
    """Envoie `text` à l'admin, sauf si `key` a déjà été notifiée il y a moins de THROTTLE s.

    Retourne True si un message est parti.
    """
    if not ADMIN_USER_ID or _bot is None:
        return False
    now = time.monotonic()
    if now - _last_sent.get(key, float("-inf")) < THROTTLE:
        _suppressed[key] = _suppressed.get(key, 0) + 1
        return False
    extra = _suppressed.pop(key, 0)
    if extra:
        text += f"\n\n(+ {extra} occurrence(s) depuis la dernière notification)"
    text = redact_tokens(text)[:MAX_LENGTH]
    _last_sent[key] = now
    try:
        await _bot.send_message(chat_id=ADMIN_USER_ID, text=text)
        return True
    except Exception as e:
        logger.warning(f"Notification admin impossible : {type(e).__name__}: {e}")
        return False
