# ============================================================
# HANDLERS_PUBLIC — Handlers des commandes publiques
# ============================================================

from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.ext import ContextTypes


from config import TZ_PARIS, CH_TNT_FR, CH_SPORT_FR, CH_TNT_BY_COUNTRY, EPG_SOURCES
from utils import (
    now_paris, get_ch_id_by_name, channel_suggestions, sanitize_md, clean_name,
    get_channels, duree_str,
    is_film, is_serie, is_sport, badges,
)
from epg_loader import load_epg, get_epg_channels
from epg_query import get_programmes_for_channel
from builders import (
    build_soir_results, build_type_results, build_sport_results,
    build_maintenant_sport, build_prime_results, build_nuit_results, iter_progs,
    normalize_discipline, live_filter_kind, split_live_keyword,
)
from analytics import compute_doublons, compute_trending
from senders import send_soir_blocs, send_type_blocs, _SEP
from keyboards import country_keyboard, day_keyboard, chaines_rapides_keyboard
from logger_utils import logger

def _channels(root, country: str) -> dict:
    cached = get_epg_channels(country)
    return cached if cached else get_channels(root)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📺 *Bot Programme TV*\n\n"
        "🕐 *Maintenant*\n"
        "/maintenant `[chaîne|sport]`  /resume  /live\n\n"
        "🌃 *Soirée*\n"
        "/soir  /prime `[pays]`  /demain  /nuit  /soir5\n\n"
        "🎬 *Par genre*\n"
        "/film  /series  /sport `[pays] [discipline] [direct]`  /sporttnt  /nouveautes\n"
        "/categorie `[type]`\n\n"
        "⭐ *Perso*\n"
        "/favoris `[ajouter|supprimer <chaîne>]`  /alerte `<mot>`  /alertes\n"
        "/calendrier `<titre>`  — ou tape `@bot <titre>` dans n'importe quelle conversation\n\n"
        "🔍 *Recherche*\n"
        "/recherche `<mot>`  /chaine `<nom>`  /prochain `<nom>`  /semaine `<nom>`  /chaines\n\n"
        "📈 *Tendances*\n"
        "/trending  /doublons\n\n"
        "🌍 Pays : `fr` 🇫🇷  \\|  `gb` 🇬🇧\n"
        "Ex: `/sport tennis`  `/sport gb darts direct`  `/live rugby`  `/prime fr`  `/maintenant arte`\n"
        "📡 Direct \\= diffusé en direct selon l'EPG",
        parse_mode="MarkdownV2"
    )

async def aide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)

async def _send_maintenant_chaine(reply_fn, country: str, cid: str):
    """Affiche le programme en cours d'une chaîne."""
    try:
        root     = await load_epg(country)
        now      = datetime.now(tz=timezone.utc)
        channels = _channels(root, country)
        nom      = clean_name(channels.get(cid, cid))
        progs    = get_programmes_for_channel(root, cid, limit=10, country=country)
        current  = next((p for p in progs if p["start"] <= now < p["stop"]), None)
        nxt      = next((p for p in progs if p["start"] > now), None)
        if not current:
            await reply_fn(f"❌ Aucun programme en cours sur *{sanitize_md(nom)}*\\.", parse_mode="MarkdownV2")
            return
        new_tag = badges(current)
        texte   = (
            f"📺 *{sanitize_md(nom)}*\n"
            f"🔴 ▶️ {sanitize_md(current['title'])}{new_tag}\n"
        )
        h_start = current["start"].astimezone(TZ_PARIS).strftime("%H:%M")
        h_stop  = current["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
        texte  += f"🕐 {h_start}–{h_stop}  ⏱ {duree_str(now, current['stop'])} restant\n"
        if current.get("desc"):
            texte += f"📝 {sanitize_md(current['desc'])}\n"
        if nxt:
            h       = nxt["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            nxt_tag = badges(nxt)
            texte  += f"\n⏭ À {h} : _{sanitize_md(nxt['title'])}{nxt_tag}_"
        await reply_fn(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur _send_maintenant_chaine")
        await reply_fn("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def _maintenant_sport(update: Update, country: str = "fr"):
    """Affiche les sports en cours (/maintenant sport [pays])."""
    msg = await update.message.reply_text("⚽ Chargement du sport en cours…")
    try:
        root    = await load_epg(country)
        now_utc = datetime.now(tz=timezone.utc)
        results = build_maintenant_sport(root, country=country)
        if not results:
            await msg.edit_text("❌ Aucun programme sport en cours.")
            return
        heure = now_utc.astimezone(TZ_PARIS).strftime("%H:%M")
        texte = f"⚽ *Sport en ce moment* à {heure} — {len(results)} chaîne\\(s\\)\n\n"
        for r in results:
            h_start = r["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h_stop  = r["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            ph_tag  = " ⚠️" if r.get("placeholder") else ""
            texte  += f"📺 *{sanitize_md(r['channel'])}*\n"
            texte  += f"🔴 {h_start}–{h_stop}  {sanitize_md(r['title'])}{ph_tag}{badges(r)}  _\\(reste {r['duree_reste']}\\)_\n"
            if r.get("desc") and not r.get("placeholder"):
                texte += f"   📝 {sanitize_md(r['desc'])}\n"
            texte += "\n"
        if len(texte) > 4096:
            texte = texte[:4000].rsplit("\n", 1)[0] + "\n…"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def maintenant(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args:
        if context.args[0].lower() == "sport":
            pays = context.args[1].lower() if len(context.args) > 1 else "fr"
            await _maintenant_sport(update, pays if pays in EPG_SOURCES else "fr")
            return
        nom_saisi = " ".join(context.args)
        cid       = get_ch_id_by_name(nom_saisi)
        if not cid:
            suggestions = channel_suggestions(nom_saisi)
            hint = (
                f"\nSuggestions : {', '.join(sanitize_md(s) for s in suggestions)}"
                if suggestions else "\nEx: tf1, m6, arte, bein1, eurosport, bbc1…"
            )
            await update.message.reply_text(
                f"❌ Chaîne *{sanitize_md(nom_saisi)}* introuvable\\." + hint
                + "\nOu: /maintenant sport",
                parse_mode="MarkdownV2"
            )
            return
        country = "gb" if cid.endswith(".uk") else "fr"
        await _send_maintenant_chaine(update.message.reply_text, country, cid)
        return
    await update.message.reply_text(
        "🌍 *En ce moment – Quel pays ?*", parse_mode="MarkdownV2",
        reply_markup=country_keyboard("now")
    )

async def soir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📅 *Quel soir ?*", parse_mode="MarkdownV2",
        reply_markup=day_keyboard("soir")
    )

async def prime(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pays = "fr"
    if context.args and context.args[0].lower() in EPG_SOURCES:
        pays = context.args[0].lower()
    await update.message.reply_text(
        f"🌟 *Prime time – Quel jour ?* \\({EPG_SOURCES[pays]['label']}\\)",
        parse_mode="MarkdownV2",
        reply_markup=day_keyboard(f"prime_{pays}")
    )

async def demain(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("⏳ Chargement de demain soir…")
    try:
        root = await load_epg("fr")
        results, channels, jour_label, now_utc = build_soir_results(root, 1)
        await send_soir_blocs(
            results, channels, jour_label, now_utc,
            send_fn=lambda t, **kw: update.message.reply_text(t, parse_mode="MarkdownV2", **kw),
            edit_fn=lambda t, **kw: msg.edit_text(t, parse_mode="MarkdownV2", **kw),
        )
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def nuit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🌙 *Nuit – Quel jour ?*", parse_mode="MarkdownV2",
        reply_markup=day_keyboard("nuit")
    )

async def film(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pays = "fr"
    if context.args and context.args[0].lower() in EPG_SOURCES:
        pays = context.args[0].lower()
    flag = EPG_SOURCES[pays]["label"]
    await update.message.reply_text(
        f"🎬 *Films – Quel jour ?* \\({flag}\\)", parse_mode="MarkdownV2",
        reply_markup=day_keyboard(f"film_{pays}")
    )

async def series(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pays = "fr"
    if context.args and context.args[0].lower() in EPG_SOURCES:
        pays = context.args[0].lower()
    flag = EPG_SOURCES[pays]["label"]
    await update.message.reply_text(
        f"📺 *Séries – Quel jour ?* \\({flag}\\)", parse_mode="MarkdownV2",
        reply_markup=day_keyboard(f"series_{pays}")
    )

async def sport(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/sport [pays] [discipline] [direct] — ex. /sport tennis, /sport gb darts direct."""
    args = list(context.args or [])
    pays = "fr"
    if args and args[0].lower() in EPG_SOURCES:
        pays = args.pop(0).lower()
    args, only_live = split_live_keyword(args)
    discipline = normalize_discipline(" ".join(args))
    disc_txt   = f" · {sanitize_md(discipline)}" if discipline else ""
    live_txt   = " · 📡 directs" if only_live else ""
    # callback_data : "sport_<pays>:<jour|w>[:<discipline>[:d]]"
    suffix = (f":{discipline}" if discipline or only_live else "") + (":d" if only_live else "")
    await update.message.reply_text(
        f"⚽ *Sport{disc_txt}{live_txt} – Quel jour ?* \\({EPG_SOURCES[pays]['label']}\\)",
        parse_mode="MarkdownV2",
        # « 7 prochains jours » seulement avec un filtre : sans, ~200 programmes par jour.
        reply_markup=day_keyboard(f"sport_{pays}", suffix, week=bool(discipline or only_live))
    )

def parse_live_args(args: list[str]) -> tuple[str, str | None, bool]:
    """/live [pays] [filtre…] [direct] → (pays, filtre, only_live)."""
    args = list(args or [])
    pays = "fr"
    if args and args[0].lower() in EPG_SOURCES:
        pays = args.pop(0).lower()
    args, only_live = split_live_keyword(args)
    filtre = " ".join(args).lower() or None
    return pays, filtre, only_live

async def live(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pays, filtre, only_live = parse_live_args(context.args)
    msg = await update.message.reply_text("🔴 Recherche des lives sport en cours…")
    try:
        root    = await load_epg(pays)
        now_utc = datetime.now(tz=timezone.utc)
        results = build_maintenant_sport(root, filtre=filtre, country=pays, only_live=only_live)
        if filtre and live_filter_kind(filtre) == "discipline":
            filtre = normalize_discipline(filtre) or filtre
        tags = [t for t in (filtre.upper() if filtre else None, "DIRECT" if only_live else None) if t]
        flag = EPG_SOURCES[pays]["label"].split()[0]
        if not results:
            await msg.edit_text(f"❌ Aucun live sport en cours {flag}"
                                + (f" ({', '.join(tags)})" if tags else "") + ".")
            return
        heure      = now_utc.astimezone(TZ_PARIS).strftime("%H:%M")
        filtre_txt = f" \\({sanitize_md(', '.join(tags))}\\)" if tags else ""
        texte = f"🔴 *Lives sport en cours {flag}*{filtre_txt} à {heure} — {len(results)} chaîne\\(s\\)\n\n"
        for r in results:
            h_start = r["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h_stop  = r["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            ph_tag  = " ⚠️" if r.get("placeholder") else ""
            texte  += f"📺 *{sanitize_md(r['channel'])}*\n"
            texte  += f"🔴 {h_start}–{h_stop}  {sanitize_md(r['title'])}{ph_tag}{badges(r)}  _\\(reste {r['duree_reste']}\\)_\n"
            if r.get("desc") and not r.get("placeholder"):
                texte += f"   📝 {sanitize_md(r['desc'])}\n"
            texte += "\n"
        if len(texte) > 4096:
            texte = texte[:4000].rsplit("\n", 1)[0] + "\n…"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur /live")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def nouveautes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🆕 *Inédits – Quel jour ?*", parse_mode="MarkdownV2",
        reply_markup=day_keyboard("nouveautes_day")
    )

async def resume(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("📋 Chargement du résumé…")
    try:
        root     = await load_epg("fr")
        now      = datetime.now(tz=timezone.utc)
        channels = _channels(root, "fr")
        texte    = f"📋 *Résumé – TNT FR*\n🕐 {now.astimezone(TZ_PARIS).strftime('%H:%M')}\n\n"
        for cid in CH_TNT_FR:
            progs   = get_programmes_for_channel(root, cid, limit=5, country="fr")
            current = next((p for p in progs if p["start"] <= now < p["stop"]), None)
            if not current:
                continue
            nom     = clean_name(channels.get(cid, cid))
            h_stop  = current["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            new_tag = badges(current)
            texte  += f"📺 *{sanitize_md(nom)}* — {sanitize_md(current['title'])}{new_tag} _\\(–{h_stop}\\)_\n"
        if len(texte) > 4096:
            texte = texte[:4000].rsplit("\n", 1)[0] + "\n…"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def soir5(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("🗓 Chargement des 5 prochains soirs…")
    try:
        root     = await load_epg("fr")
        channels = _channels(root, "fr")
        vedettes = EPG_SOURCES["fr"]["vedettes"]
        texte    = "🗓 *5 Prochains soirs – TNT FR*\n\n"
        for day_offset in range(5):
            results, _, jour_label, _ = build_soir_results(root, day_offset)
            texte += f"{_SEP}\n📅 *{jour_label}*\n"
            for cid in vedettes:
                day_results = [r for r in results if r["ch_id"] == cid]
                if not day_results:
                    continue
                nom    = clean_name(channels.get(cid, cid))
                primes = [r for r in day_results if r["start"].astimezone(TZ_PARIS).hour >= 20]
                r      = primes[0] if primes else day_results[0]
                h      = r["start"].astimezone(TZ_PARIS).strftime("%H:%M")
                new_tag = badges(r)
                texte += f"📺 *{sanitize_md(nom)}* {h}  {sanitize_md(r['title'])}{new_tag}\n"
            texte += "\n"
        if len(texte) > 4096:
            texte = texte[:4000].rsplit("\n", 1)[0] + "\n…"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def doublons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("🔁 Recherche des doublons TNT…")
    try:
        root     = await load_epg("fr")
        now_utc  = datetime.now(tz=timezone.utc)
        end_utc  = now_utc + timedelta(hours=6)
        channels = _channels(root, "fr")
        ch_set   = set(CH_TNT_FR)
        doublons_list = compute_doublons(iter_progs(root, ch_set, "fr"), channels, now_utc, end_utc)
        if not doublons_list:
            await msg.edit_text("✅ Aucun doublon TNT sur les 6 prochaines heures.")
            return
        texte = f"🔁 *Doublons TNT FR* \\(prochaines 6h\\)\n_{len(doublons_list)} titre\\(s\\) en doublon_\n\n"
        for title, chs in doublons_list:
            texte += f"▶️ *{sanitize_md(title)}*\n"
            for ch in chs:
                texte += f"  📺 {sanitize_md(ch)}\n"
            texte += "\n"
        if len(texte) > 4096:
            texte = texte[:4000].rsplit("\n", 1)[0] + "\n…"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def trending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await update.message.reply_text("📈 Calcul des tendances…")
    try:
        root    = await load_epg("fr")
        now_utc = datetime.now(tz=timezone.utc)
        end_utc = now_utc + timedelta(hours=24)
        ch_set  = set(CH_TNT_FR) | set(CH_SPORT_FR)
        top = compute_trending(iter_progs(root, ch_set, "fr"), now_utc, end_utc)
        if not top:
            await msg.edit_text("📈 Aucun titre tendance trouvé aujourd'hui.")
            return
        texte = "📈 *Titres tendance du jour*\n_\\(diffusés plusieurs fois sur 24h\\)_\n\n"
        for i, (title, count) in enumerate(top, 1):
            texte += f"{i}\\. {sanitize_md(title)} ×{count}\n"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def chaine(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "Usage : `/chaine <nom>`\nEx: `/chaine tf1`, `/chaine bbc1`",
            parse_mode="MarkdownV2"
        )
        return
    nom_saisi = " ".join(context.args)
    cid       = get_ch_id_by_name(nom_saisi)
    if not cid:
        suggestions = channel_suggestions(nom_saisi)
        hint = (
            f"\nSuggestions : {', '.join(sanitize_md(s) for s in suggestions)}"
            if suggestions else "\nEx: tf1, m6, arte, bbc1…"
        )
        await update.message.reply_text(
            f"❌ Chaîne *{sanitize_md(nom_saisi)}* introuvable\\." + hint,
            parse_mode="MarkdownV2"
        )
        return
    country = "gb" if cid.endswith(".uk") else "fr"
    msg = await update.message.reply_text("⏳ Chargement…")
    try:
        root     = await load_epg(country)
        channels = _channels(root, country)
        nom      = clean_name(channels.get(cid, cid))
        progs    = get_programmes_for_channel(root, cid, limit=8, country=country)
        now      = datetime.now(tz=timezone.utc)
        if not progs:
            await msg.edit_text(f"❌ Aucun programme pour *{sanitize_md(nom)}*\\.", parse_mode="MarkdownV2")
            return
        texte = f"📺 *{sanitize_md(nom)}*\n\n"
        for p in progs:
            h_start  = p["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h_stop   = p["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            en_cours = "🔴 " if p["start"] <= now < p["stop"] else ""
            new_tag  = badges(p)
            texte   += f"{en_cours}{h_start}–{h_stop}  {sanitize_md(p['title'])}{new_tag}\n"
            if p.get("desc"):
                texte += f"   📝 {sanitize_md(p['desc'])}\n"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def prochain(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "Usage : `/prochain <nom>`\nEx: `/prochain tf1`, `/prochain bbc1`",
            parse_mode="MarkdownV2"
        )
        return
    nom_saisi = " ".join(context.args)
    cid       = get_ch_id_by_name(nom_saisi)
    if not cid:
        suggestions = channel_suggestions(nom_saisi)
        hint = (
            f"\nSuggestions : {', '.join(sanitize_md(s) for s in suggestions)}"
            if suggestions else "\nEx: tf1, m6, arte, bbc1…"
        )
        await update.message.reply_text(
            f"❌ Chaîne *{sanitize_md(nom_saisi)}* introuvable\\." + hint,
            parse_mode="MarkdownV2"
        )
        return
    country = "gb" if cid.endswith(".uk") else "fr"
    msg = await update.message.reply_text("⏳ Chargement…")
    try:
        root     = await load_epg(country)
        channels = _channels(root, country)
        nom      = clean_name(channels.get(cid, cid))
        progs    = get_programmes_for_channel(root, cid, limit=3, country=country)
        now      = datetime.now(tz=timezone.utc)
        current  = next((p for p in progs if p["start"] <= now < p["stop"]), None)
        nxt      = next((p for p in progs if p["start"] > now), None)
        if not current and not nxt:
            await msg.edit_text(f"❌ Aucun programme à venir pour *{sanitize_md(nom)}*\\.", parse_mode="MarkdownV2")
            return

        def _ligne(p):
            h_start = p["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h_stop  = p["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            new_tag = badges(p)
            return f"{h_start}–{h_stop}  {sanitize_md(p['title'])}{new_tag}"

        texte = f"📺 *{sanitize_md(nom)}*\n"
        if current:
            texte += f"🔴 En ce moment : {_ligne(current)}\n"
        if nxt:
            label = "Ensuite" if current else "Prochain"
            texte += f"▶️ {label} : {_ligne(nxt)}\n"
        await msg.edit_text(texte, parse_mode="MarkdownV2")
    except Exception as e:
        logger.exception("Erreur handler")
        await msg.edit_text("❌ Une erreur est survenue, réessaie dans quelques instants.")

async def chaines(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📋 *Chaînes – Quel pays ?*", parse_mode="MarkdownV2",
        reply_markup=country_keyboard("list")
    )

async def recherche(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "Usage : `/recherche <mot>`\nEx: `/recherche star wars`",
            parse_mode="MarkdownV2"
        )
        return
    mot = " ".join(context.args)
    context.user_data.pop("search_mot", None)
    context.user_data["search_mot"] = mot
    await update.message.reply_text(
        f"🔍 *{sanitize_md(mot)}* — Quel pays ?", parse_mode="MarkdownV2",
        reply_markup=country_keyboard("search")
    )

async def sporttnt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🏟 *Sport TNT – Quel jour ?*", parse_mode="MarkdownV2",
        reply_markup=day_keyboard("sporttnt")
    )

async def get_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"🆔 Ton user ID : `{update.effective_user.id}`", parse_mode="MarkdownV2"
    )
