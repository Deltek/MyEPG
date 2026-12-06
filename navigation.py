# ============================================================
# NAVIGATION — /semaine <chaîne> (#55) et /categorie <type> (#53)
# ============================================================

from collections import Counter
from datetime import datetime, timezone

from telegram import Update
from telegram.ext import ContextTypes

from builders import build_type_results, normalize_discipline, _time_window
from config import EPG_SOURCES, CH_TNT_BY_COUNTRY, CH_TNT_FR
from epg_loader import load_epg, get_epg_index
from favoris import country_of, channel_label
from keyboards import day_keyboard
from logger_utils import logger
from senders import send_type_blocs
from utils import get_ch_id_by_name, channel_suggestions, sanitize_md, parse_xmltv_time

def _fns(query) -> dict:
    return {
        "edit_fn": lambda t, **kw: query.edit_message_text(t, parse_mode="MarkdownV2", **kw),
        "send_fn": lambda t, **kw: query.message.reply_text(t, parse_mode="MarkdownV2", **kw),
    }

# ── /semaine <chaîne> ────────────────────────────────────────────────────
# Journée TV complète : 06h → 06h le lendemain (soirée et nuit comprises).

async def semaine(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nom = " ".join(context.args or [])
    if not nom:
        await update.message.reply_text(
            "Usage : `/semaine <chaîne>`\nEx: `/semaine tf1`, `/semaine bbc1`", parse_mode="MarkdownV2")
        return
    cid = get_ch_id_by_name(nom)
    if not cid:
        sugg = channel_suggestions(nom)
        hint = f"\nSuggestions : {', '.join(sanitize_md(s) for s in sugg)}" if sugg else ""
        await update.message.reply_text(
            f"❌ Chaîne *{sanitize_md(nom)}* introuvable\\.{hint}", parse_mode="MarkdownV2")
        return
    await update.message.reply_text(
        f"📺 *{sanitize_md(channel_label(cid))}* – Quel jour ?", parse_mode="MarkdownV2",
        reply_markup=day_keyboard("semaine", f":{cid}"),
    )

def build_channel_day(root, cid: str, day_offset: int):
    """Programmes d'une chaîne sur une journée TV (06h → 06h)."""
    return build_type_results(root, day_offset, None, ch_set={cid}, country=country_of(cid),
                              hour_start=6, hour_end=6)

async def callback_semaine(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    # callback_data : "semaine:<jour>:<channel_id>"
    _, day_str, cid = query.data.split(":", 2)
    await query.edit_message_text("⏳ Chargement…")
    try:
        root = await load_epg(country_of(cid))
        results, jour_label, now_utc = build_channel_day(root, cid, int(day_str))
        if not results:
            await query.edit_message_text(
                f"❌ Aucun programme pour *{sanitize_md(channel_label(cid))}* le "
                f"{sanitize_md(jour_label)} \\(l'EPG ne couvre peut\\-être pas ce jour\\)\\.",
                parse_mode="MarkdownV2")
            return
        await send_type_blocs(
            results, jour_label, now_utc,
            header=f"📺 *{sanitize_md(channel_label(cid))}* — {len(results)} programme\\(s\\)",
            ch_order_list=[cid], **_fns(query),
        )
    except Exception:
        logger.exception("Erreur callback_semaine")
        await query.edit_message_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

# ── /categorie <type> ────────────────────────────────────────────────────
# Correspondance partielle (sans accents ni espaces) avec les <category> de
# l'EPG, sur les chaînes TNT (FR) / gratuites (GB), de 06h à minuit.

CATEGORY_ALIASES = {
    "jeunesse": ("jeunesse", "dessinanime", "seriedanimation", "childrens", "animation"),
    "doc":      ("documentaire", "documentary"),
    "docu":     ("documentaire", "documentary"),
    "info":     ("journal", "magazinedinformation", "news"),
    "cuisine":  ("cuisine", "gastronomie", "cookery"),
    "musique":  ("musique", "clips", "concert", "music"),
    "telerealite": ("telerealite", "reality"),
}

def category_terms(mot: str) -> tuple[str, ...]:
    return CATEGORY_ALIASES.get(mot, (mot,))

def category_filter(mot: str):
    terms = category_terms(mot)
    def keep(prog) -> bool:
        cats = [normalize_discipline(c.text) for c in prog.findall("category") if c.text]
        return any(t in c for c in cats for t in terms)
    return keep

def top_categories(country: str, n: int = 20) -> list[tuple[str, int]]:
    """Catégories les plus présentes aujourd'hui sur les chaînes TNT/gratuites."""
    start, end, _ = _time_window(0, 6, 0)
    index, cnt = get_epg_index(country), Counter()
    for cid in CH_TNT_BY_COUNTRY.get(country, CH_TNT_FR):
        for prog in index.get(cid, []):
            try:
                if not start <= parse_xmltv_time(prog.get("start", "")) < end:
                    continue
            except ValueError:
                continue
            for c in prog.findall("category"):
                if c.text:
                    cnt[c.text.strip()] += 1
    return cnt.most_common(n)

async def categorie(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = list(context.args or [])
    pays = "fr"
    if args and args[0].lower() in EPG_SOURCES:
        pays = args.pop(0).lower()
    mot  = normalize_discipline(" ".join(args))
    flag = EPG_SOURCES[pays]["label"]
    if not mot:
        await load_epg(pays)
        top = top_categories(pays)
        lignes = "\n".join(f"• {sanitize_md(c)} _\\({n}\\)_" for c, n in top) or "_Aucune catégorie_"
        await update.message.reply_text(
            f"🗂 *Catégories du jour – {flag}*\n{lignes}\n\n"
            f"Ex: `/categorie documentaire`, `/categorie jeunesse`, `/categorie gb comedy`",
            parse_mode="MarkdownV2")
        return
    await update.message.reply_text(
        f"🗂 *{sanitize_md(mot)}* – Quel jour ? \\({flag}\\)", parse_mode="MarkdownV2",
        reply_markup=day_keyboard(f"cat_{pays}", f":{mot}"),
    )

async def callback_categorie(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    # callback_data : "cat_<pays>:<jour>:<mot>"
    action, day_str, mot = query.data.split(":", 2)
    pays = action.split("_", 1)[1]
    mot  = normalize_discipline(mot)
    flag = EPG_SOURCES[pays]["label"]
    await query.edit_message_text("⏳ Chargement…")
    try:
        root = await load_epg(pays)
        ch_list = CH_TNT_BY_COUNTRY.get(pays, CH_TNT_FR)
        results, jour_label, now_utc = build_type_results(
            root, int(day_str), category_filter(mot), ch_set=set(ch_list), country=pays,
            hour_start=6, hour_end=0)
        if not results:
            await query.edit_message_text(
                f"❌ Aucun programme *{sanitize_md(mot)}* le {sanitize_md(jour_label)} {sanitize_md(flag)}\\.\n"
                f"💡 `/categorie` seul liste les catégories du jour\\.", parse_mode="MarkdownV2")
            return
        await send_type_blocs(
            results, jour_label, now_utc,
            header=f"🗂 *{sanitize_md(mot)} – {flag}* — {len(results)} programme\\(s\\)",
            ch_order_list=ch_list, **_fns(query),
        )
    except Exception:
        logger.exception("Erreur callback_categorie")
        await query.edit_message_text("❌ Une erreur est survenue, réessaie dans quelques instants.")
