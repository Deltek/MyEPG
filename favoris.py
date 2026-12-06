# ============================================================
# FAVORIS — /favoris : chaînes préférées de chaque utilisateur (#50)
# ============================================================
# Liste de channel_id dans context.user_data["favoris"], persistée (#57).
#   /favoris                     → en ce moment + à suivre sur chaque favori
#   /favoris ajouter <chaîne>    → ajoute (alias comme /chaine : tf1, bein1, bbc1…)
#   /favoris supprimer <chaîne>  → retire
#   /favoris liste               → chaînes enregistrées

from datetime import datetime, timezone

from telegram import Update
from telegram.ext import ContextTypes

from config import TZ_PARIS
from epg_loader import load_epg, get_epg_channels
from epg_query import get_programmes_for_channel
from logger_utils import logger
from utils import get_ch_id_by_name, channel_suggestions, sanitize_md, clean_name, badges

MAX_FAVORIS = 8
_ADD = {"ajouter", "ajoute", "add", "+"}
_DEL = {"supprimer", "supprime", "retirer", "retire", "del", "-"}
_LIST = {"liste", "list"}

USAGE = (
    "⭐ *Favoris*\n"
    "`/favoris ajouter tf1` — ajoute une chaîne\n"
    "`/favoris supprimer tf1` — la retire\n"
    "`/favoris liste` — chaînes enregistrées\n"
    "`/favoris` — en ce moment sur tes favoris\n"
    f"Jusqu'à {MAX_FAVORIS} chaînes\\."
)

def country_of(cid: str) -> str:
    return "gb" if cid.endswith(".uk") else "fr"

def channel_label(cid: str) -> str:
    return clean_name(get_epg_channels(country_of(cid)).get(cid, cid.rsplit(".", 1)[0]))

def get_favoris(user_data: dict) -> list[str]:
    return user_data.setdefault("favoris", [])

def add_favori(user_data: dict, cid: str) -> str:
    """'added', 'exists' ou 'full'."""
    favs = get_favoris(user_data)
    if cid in favs:
        return "exists"
    if len(favs) >= MAX_FAVORIS:
        return "full"
    favs.append(cid)
    return "added"

def remove_favori(user_data: dict, cid: str) -> bool:
    favs = get_favoris(user_data)
    if cid in favs:
        favs.remove(cid)
        return True
    return False

async def _reply(update: Update, text: str):
    await update.message.reply_text(text, parse_mode="MarkdownV2")

async def favoris(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = list(context.args or [])
    sub  = args[0].lower() if args else ""
    if sub in _ADD or sub in _DEL:
        nom = " ".join(args[1:])
        if not nom:
            await _reply(update, USAGE)
            return
        cid = get_ch_id_by_name(nom)
        if not cid:
            sugg = channel_suggestions(nom)
            hint = f"\nSuggestions : {', '.join(sanitize_md(s) for s in sugg)}" if sugg else ""
            await _reply(update, f"❌ Chaîne *{sanitize_md(nom)}* introuvable\\.{hint}")
            return
        label = sanitize_md(channel_label(cid))
        if sub in _ADD:
            res = add_favori(context.user_data, cid)
            await _reply(update, {
                "added":  f"⭐ *{label}* ajoutée aux favoris\\.",
                "exists": f"ℹ️ *{label}* est déjà dans tes favoris\\.",
                "full":   f"❌ {MAX_FAVORIS} favoris maximum : retire d'abord une chaîne\\.",
            }[res])
        else:
            ok = remove_favori(context.user_data, cid)
            await _reply(update, f"🗑 *{label}* retirée des favoris\\." if ok
                         else f"ℹ️ *{label}* n'est pas dans tes favoris\\.")
        return
    favs = get_favoris(context.user_data)
    if sub in _LIST:
        if not favs:
            await _reply(update, "Aucun favori\\.\n\n" + USAGE)
            return
        await _reply(update, "⭐ *Tes favoris*\n" + "\n".join(
            f"• {sanitize_md(channel_label(c))}" for c in favs))
        return
    if sub:
        await _reply(update, USAGE)
        return
    if not favs:
        await _reply(update, "Aucun favori pour l'instant\\.\n\n" + USAGE)
        return
    msg = await update.message.reply_text("⏳ Chargement de tes favoris…")
    try:
        await msg.edit_text(await build_favoris_text(favs), parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur /favoris")
        await msg.edit_text(f"❌ Erreur : {e}")

async def build_favoris_text(favs: list[str]) -> str:
    """En cours + 2 suivants pour chaque chaîne favorite (MarkdownV2)."""
    now    = datetime.now(tz=timezone.utc)
    blocs  = ["⭐ *Tes favoris*"]
    roots  = {}
    for cid in favs:
        country = country_of(cid)
        if country not in roots:
            roots[country] = await load_epg(country)
        progs = get_programmes_for_channel(roots[country], cid, limit=3, country=country)
        bloc  = f"\n📺 *{sanitize_md(channel_label(cid))}*"
        if not progs:
            bloc += "\n   _Pas de programme dans l'EPG_"
        for p in progs:
            h1 = p["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h2 = p["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            en_cours = "🔴 " if p["start"] <= now < p["stop"] else "   "
            bloc += f"\n{en_cours}{h1}–{h2}  {sanitize_md(p['title'])}{badges(p)}"
        blocs.append(bloc)
    return "\n".join(blocs)   # ≤ 8 chaînes × 4 lignes : bien sous 4096
