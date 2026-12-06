# ============================================================
# BROADCAST — /broadcast <message> : annonce à tous les utilisateurs (#58)
# ============================================================
# - Admin uniquement, avec aperçu et confirmation (bouton) avant l'envoi.
# - Texte brut (pas de MarkdownV2) : envoyé tel que tapé.
# - Envoi en tâche de fond, ~20 messages/s (limite Telegram : 30/s), pour ne
#   pas bloquer les autres commandes pendant la diffusion.
# - Utilisateurs qui ont bloqué le bot (Forbidden) : retirés de la liste.

import asyncio

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import Forbidden, RetryAfter
from telegram.ext import ContextTypes

from config import ADMIN_USER_ID
from decorators import admin_only
from logger_utils import logger
from state import get_known_users, remove_user

SEND_DELAY = 0.05
_PENDING   = "broadcast_pending"
_tasks: set[asyncio.Task] = set()

@admin_only
async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.partition(" ")[2].strip() if update.message.text else ""
    if not text:
        await update.message.reply_text(
            "Usage : /broadcast <message>\n"
            "Le message est envoyé tel quel (texte brut) à tous les utilisateurs connus, "
            "après confirmation."
        )
        return
    dest = len(get_known_users() - {ADMIN_USER_ID})
    context.user_data[_PENDING] = text
    await update.message.reply_text(
        f"📣 Aperçu — sera envoyé à {dest} utilisateur(s) :\n\n{text}",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton(f"✅ Envoyer ({dest})", callback_data="broadcast:send"),
            InlineKeyboardButton("❌ Annuler",           callback_data="broadcast:cancel"),
        ]]),
    )

async def callback_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.from_user.id != ADMIN_USER_ID:
        await query.answer("⛔ Réservé à l'administrateur.", show_alert=True)
        return
    await query.answer()
    text = context.user_data.pop(_PENDING, None)
    if query.data == "broadcast:cancel" or not text:
        await query.edit_message_text("❌ Diffusion annulée." if text else "⚠️ Aucun message en attente.")
        return
    recipients = sorted(get_known_users() - {ADMIN_USER_ID})
    await query.edit_message_text(f"📣 Diffusion en cours vers {len(recipients)} utilisateur(s)…")
    task = asyncio.create_task(_send_all(context.bot, recipients, text, query.message))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)

async def send_one(bot, user_id: int, text: str) -> str:
    """'ok', 'blocked' (utilisateur retiré) ou 'error'."""
    for _ in range(2):
        try:
            await bot.send_message(chat_id=user_id, text=text)
            return "ok"
        except RetryAfter as e:
            await asyncio.sleep(float(getattr(e, "retry_after", 1)) + 0.5)
        except Forbidden:
            remove_user(user_id)
            return "blocked"
        except Exception as e:
            logger.warning(f"Broadcast : échec d'envoi ({type(e).__name__}: {e})")
            return "error"
    return "error"

async def _send_all(bot, recipients: list[int], text: str, status_message) -> dict:
    counts = {"ok": 0, "blocked": 0, "error": 0}
    for user_id in recipients:
        counts[await send_one(bot, user_id, text)] += 1
        await asyncio.sleep(SEND_DELAY)
    logger.info(f"Broadcast terminé : {counts}")
    try:
        await status_message.edit_text(
            f"📣 Diffusion terminée : ✅ {counts['ok']} envoyé(s), "
            f"🚫 {counts['blocked']} ont bloqué le bot (retirés), ⚠️ {counts['error']} échec(s)."
        )
    except Exception:
        pass
    return counts
