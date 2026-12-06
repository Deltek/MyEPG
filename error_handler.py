# ============================================================
# ERROR_HANDLER — Gestionnaire d'erreurs global (Application.add_error_handler)
# ============================================================
# Sans lui, PTB loggue chaque exception avec un traceback complet
# (« No error handlers are registered »), y compris les incidents bénins.
#   - Bénins (réseau passager, bouton expiré, message inchangé) : une ligne
#     en WARNING, sans traceback.
#   - Le reste : ERROR avec traceback, visible dans /logs, et message privé
#     à l'admin (admin_notify, au plus un par heure et par type d'erreur).

from telegram import Update
from telegram.error import BadRequest, NetworkError, TimedOut, RetryAfter
from telegram.ext import ContextTypes

from logger_utils import logger
from admin_notify import notify_admin

# Messages BadRequest sans conséquence (Telegram, insensible à la casse).
_BENIGN_BAD_REQUESTS = (
    "query is too old",          # bouton cliqué après un redémarrage / trop tard
    "message is not modified",   # double clic sur le même bouton
)

def classify_error(error: Exception) -> str:
    """'benign' si l'erreur est passagère ou sans conséquence, 'error' sinon."""
    if isinstance(error, BadRequest):            # sous-classe de NetworkError : tester d'abord
        msg = str(error).lower()
        return "benign" if any(m in msg for m in _BENIGN_BAD_REQUESTS) else "error"
    if isinstance(error, (TimedOut, RetryAfter, NetworkError)):
        return "benign"
    return "error"

def _describe(update: object) -> str:
    """Contexte court de l'update : commande ou callback, sans données personnelles."""
    if not isinstance(update, Update):
        return "hors update"
    if update.callback_query and update.callback_query.data:
        return f"callback {update.callback_query.data.split(':', 1)[0]}"
    if update.effective_message and update.effective_message.text:
        return f"message {update.effective_message.text.split()[0][:32]}"
    return "update"

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    error = context.error
    where = _describe(update)
    if classify_error(error) == "benign":
        logger.warning(f"Erreur bénigne ({where}) : {type(error).__name__}: {error}")
        return
    logger.error(f"Erreur non gérée ({where}) : {type(error).__name__}: {error}", exc_info=error)
    await notify_admin(
        f"error:{type(error).__name__}:{where}",
        f"❌ Erreur non gérée ({where})\n{type(error).__name__}: {str(error)[:300]}\n\nDétails : /logs",
    )

# ── Échec d'une commande : message générique à l'utilisateur ─────────────
ERREUR_GENERIQUE = "❌ Une erreur est survenue, réessaie dans quelques instants."

async def report_failure(reply, where: str) -> None:
    """À appeler dans un `except` : logge l'exception en cours (traceback,
    visible dans /logs) et prévient l'utilisateur via `reply(texte)`."""
    logger.exception(where)
    try:
        await reply(ERREUR_GENERIQUE)
    except Exception as e:                     # message supprimé, bouton expiré…
        logger.warning(f"Message d'erreur non envoyé : {type(e).__name__}: {e}")
