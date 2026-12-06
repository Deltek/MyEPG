# ============================================================
# RATE_LIMIT — Anti-flood des commandes et boutons (#56)
# ============================================================
# TypeHandler en group=-1 (avant tout handler) : au-delà de MAX_CALLS
# commandes/clics par utilisateur sur PERIOD secondes, l'update est ignoré
# (ApplicationHandlerStop) et l'utilisateur prévenu une seule fois par
# fenêtre. L'admin et les requêtes inline (frappe en cours) ne sont pas limités.
# État en mémoire seulement : il n'a pas à survivre à un redémarrage.

import time
from collections import deque

from telegram import Update
from telegram.ext import ApplicationHandlerStop, ContextTypes

from config import ADMIN_USER_ID

MAX_CALLS = 10
PERIOD    = 30

_history: dict[int, deque] = {}
_warned:  dict[int, float] = {}

def reset():
    _history.clear()
    _warned.clear()

def allow(user_id: int, now: float | None = None) -> bool:
    """Enregistre un appel ; False si l'utilisateur dépasse la limite."""
    now = time.monotonic() if now is None else now
    h = _history.setdefault(user_id, deque())
    while h and now - h[0] >= PERIOD:
        h.popleft()
    if len(h) >= MAX_CALLS:
        return False
    h.append(now)
    return True

async def rate_limit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    is_command = bool(update.message and update.message.text and update.message.text.startswith("/"))
    if not user or user.id == ADMIN_USER_ID or not (is_command or update.callback_query):
        return
    now = time.monotonic()
    if allow(user.id, now):
        return
    if now - _warned.get(user.id, float("-inf")) >= PERIOD:
        _warned[user.id] = now
        text = f"⏳ Trop de requêtes : réessaie dans quelques secondes (max {MAX_CALLS} en {PERIOD} s)."
        if update.callback_query:
            await update.callback_query.answer(text, show_alert=True)
        else:
            await update.message.reply_text(text)
    elif update.callback_query:
        await update.callback_query.answer()
    raise ApplicationHandlerStop
