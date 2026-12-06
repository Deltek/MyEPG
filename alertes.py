# ============================================================
# ALERTES — /alerte <mot> : prévenir quand un programme va commencer (#51)
# ============================================================
# Mots dans context.user_data["alertes"], persistés (#57).
# Un job (JobQueue, toutes les INTERVAL s) cherche dans les EPG déjà chargés
# les programmes des chaînes TNT et sport qui commencent dans l'heure, et
# envoie à chaque utilisateur un seul message regroupant ses correspondances.
# Chaque programme n'est signalé qu'une fois (user_data["alertes_envoyees"]).

import asyncio
import time
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.error import Forbidden
from telegram.ext import ContextTypes

from config import TZ_PARIS, CH_TNT_BY_COUNTRY, CH_SPORT_BY_COUNTRY, EPG_SOURCES
from epg_loader import get_cache, get_epg_index, get_epg_channels
from logger_utils import logger
from utils import parse_xmltv_time, clean_title, clean_name, sanitize_md, _strip_accents

MAX_ALERTES  = 10
MIN_LEN      = 3
INTERVAL     = 900          # 15 min
WINDOW       = 3600         # programmes qui commencent dans l'heure
MAX_PER_MSG  = 10
_SENT_TTL    = 2 * 86400

USAGE = (
    "🔔 *Alertes*\n"
    "`/alerte football` — préviens\\-moi quand un programme contenant ce mot commence dans l'heure\n"
    "`/alerte supprimer football` — retire l'alerte\n"
    "`/alertes` — liste tes alertes\n"
    f"Jusqu'à {MAX_ALERTES} alertes, sur les chaînes TNT et sport\\."
)

def normalize(text: str) -> str:
    return " ".join(_strip_accents(text.lower()).split())

def get_alertes(user_data: dict) -> list[str]:
    return user_data.setdefault("alertes", [])

async def _reply(update: Update, text: str):
    await update.message.reply_text(text, parse_mode="MarkdownV2")

async def alerte(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = list(context.args or [])
    if not args:
        await _reply(update, USAGE)
        return
    alertes = get_alertes(context.user_data)
    if args[0].lower() in ("supprimer", "supprime", "retirer", "del", "-"):
        mot = normalize(" ".join(args[1:]))
        if mot in alertes:
            alertes.remove(mot)
            await _reply(update, f"🗑 Alerte *{sanitize_md(mot)}* supprimée\\.")
        else:
            await _reply(update, f"ℹ️ Pas d'alerte *{sanitize_md(mot)}*\\.")
        return
    mot = normalize(" ".join(args))
    if len(mot) < MIN_LEN:
        await _reply(update, f"❌ Mot trop court \\({MIN_LEN} caractères minimum\\)\\.")
    elif mot in alertes:
        await _reply(update, f"ℹ️ Alerte *{sanitize_md(mot)}* déjà active\\.")
    elif len(alertes) >= MAX_ALERTES:
        await _reply(update, f"❌ {MAX_ALERTES} alertes maximum : supprime\\-en une d'abord\\.")
    else:
        alertes.append(mot)
        await _reply(update, f"🔔 Alerte *{sanitize_md(mot)}* activée : je te préviens quand un "
                             f"programme correspondant commence dans l'heure\\.")

async def lister_alertes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    alertes = get_alertes(context.user_data)
    if not alertes:
        await _reply(update, "Aucune alerte\\.\n\n" + USAGE)
        return
    await _reply(update, "🔔 *Tes alertes*\n" + "\n".join(f"• {sanitize_md(a)}" for a in alertes))

# ── Job périodique ───────────────────────────────────────────────────────

def upcoming_programmes(now: datetime, window: int = WINDOW) -> list[dict]:
    """Programmes des chaînes TNT/sport qui commencent dans [now, now+window[,
    dans les EPG déjà en cache (aucun téléchargement déclenché)."""
    end, out = now + timedelta(seconds=window), []
    for country in EPG_SOURCES:
        if get_cache(country)["tree"] is None:
            continue
        index    = get_epg_index(country)
        channels = get_epg_channels(country)
        for cid in dict.fromkeys(CH_TNT_BY_COUNTRY.get(country, []) + CH_SPORT_BY_COUNTRY.get(country, [])):
            for prog in index.get(cid, []):
                s = prog.get("start")
                try:
                    start = parse_xmltv_time(s)
                except (TypeError, ValueError):
                    continue
                if now <= start < end:
                    title = clean_title(prog.findtext("title", default=""))
                    out.append({"key": f"{cid}|{s}", "start": start, "title": title,
                                "norm": normalize(title), "channel": clean_name(channels.get(cid, cid))})
    return out

def matches_for(alertes: list[str], upcoming: list[dict], sent: dict) -> list[tuple[str, dict]]:
    found = []
    for p in upcoming:
        if p["key"] in sent:
            continue
        mot = next((a for a in alertes if a in p["norm"]), None)
        if mot:
            found.append((mot, p))
    return sorted(found, key=lambda x: x[1]["start"])

def format_alert(found: list[tuple[str, dict]], now: datetime) -> str:
    lignes = ["🔔 Bientôt à l'antenne :"]
    for mot, p in found[:MAX_PER_MSG]:
        dans = max(0, int((p["start"] - now).total_seconds() // 60))
        lignes.append(f"• {p['start'].astimezone(TZ_PARIS):%H:%M} (dans {dans} min) — "
                      f"{p['title']} — {p['channel']}  [{mot}]")
    if len(found) > MAX_PER_MSG:
        lignes.append(f"… et {len(found) - MAX_PER_MSG} autre(s).")
    return "\n".join(lignes)

async def check_alertes(context: ContextTypes.DEFAULT_TYPE):
    app = context.application
    users = {uid: ud for uid, ud in app.user_data.items() if ud.get("alertes")}
    if not users:
        return
    now      = datetime.now(tz=timezone.utc)
    upcoming = await asyncio.to_thread(upcoming_programmes, now)
    touched  = []
    for uid, ud in users.items():
        sent  = ud.setdefault("alertes_envoyees", {})
        limit = time.time() - _SENT_TTL
        for k in [k for k, t in sent.items() if t < limit]:
            del sent[k]
        found = matches_for(ud["alertes"], upcoming, sent)
        if not found:
            continue
        try:
            await context.bot.send_message(chat_id=uid, text=format_alert(found, now))
        except Forbidden:
            ud["alertes"] = []          # l'utilisateur a bloqué le bot
        except Exception as e:
            logger.warning(f"Alerte non envoyée ({type(e).__name__}: {e})")
            continue
        for _, p in found:
            sent[p["key"]] = time.time()
        touched.append(uid)
    if touched:
        # user_data modifié hors d'un update : à signaler pour la persistance.
        app.mark_data_for_update_persistence(user_ids=touched)

def schedule(app) -> bool:
    """Programme le job d'alertes ; False si la JobQueue n'est pas installée."""
    if app.job_queue is None:
        logger.warning("JobQueue indisponible (installer python-telegram-bot[job-queue]) : alertes désactivées.")
        return False
    app.job_queue.run_repeating(check_alertes, interval=INTERVAL, first=120, name="alertes")
    return True
