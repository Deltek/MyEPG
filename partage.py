# ============================================================
# PARTAGE — /calendrier (.ics, #112) et mode inline (@bot <mot>, #111)
# ============================================================
# Les deux cherchent les prochains programmes dont le titre contient un mot,
# sur les chaînes TNT/gratuites et sport d'un pays.

from datetime import datetime, timedelta, timezone
from hashlib import sha1
from io import BytesIO

from telegram import (
    InlineKeyboardButton, InlineKeyboardMarkup, InlineQueryResultArticle,
    InputTextMessageContent, Update,
)
from telegram.ext import ContextTypes

from config import EPG_SOURCES, TZ_PARIS, CH_TNT_BY_COUNTRY, CH_SPORT_BY_COUNTRY
from epg_loader import load_epg, get_epg_index, get_epg_channels
from logger_utils import logger
from utils import (
    parse_xmltv_time, clean_title, clean_desc, clean_name, sanitize_md, badges,
    episode_label, _strip_accents,
)

def _norm(text: str) -> str:
    return " ".join(_strip_accents(text.lower()).split())

def split_country(words: list[str]) -> tuple[str, str]:
    """« gb darts » → ("gb", "darts") ; pays FR par défaut."""
    words = list(words)
    pays = words.pop(0).lower() if words and words[0].lower() in EPG_SOURCES else "fr"
    return pays, " ".join(words).strip()

def find_upcoming(country: str, mot: str, limit: int = 10, now: datetime | None = None) -> list[dict]:
    """Prochains programmes (en cours compris) dont le titre contient `mot`, triés par début."""
    now, needle = now or datetime.now(tz=timezone.utc), _norm(mot)
    if len(needle) < 2:
        return []
    index, channels, found = get_epg_index(country), get_epg_channels(country), []
    for cid in dict.fromkeys(CH_TNT_BY_COUNTRY.get(country, []) + CH_SPORT_BY_COUNTRY.get(country, [])):
        for prog in index.get(cid, []):
            title = clean_title(prog.findtext("title", default=""))
            if needle not in _norm(title):
                continue
            try:
                start = parse_xmltv_time(prog.get("start", ""))
                stop  = parse_xmltv_time(prog.get("stop", ""))
            except ValueError:
                continue
            if stop <= now:
                continue
            desc = prog.findtext("desc") or ""
            found.append({
                "start": start, "stop": stop, "title": title, "desc": clean_desc(desc, title),
                "channel": clean_name(channels.get(cid, cid)), "ch_id": cid,
                "new": prog.find("new") is not None, "live": prog.find("live") is not None,
                "episode": episode_label(prog), "start_raw": prog.get("start", ""),
            })
    found.sort(key=lambda p: (p["start"], p["channel"]))
    return found[:limit]

def describe(p: dict) -> str:
    """« Ven. 11/12 20:30 · TF1 » (heure de Paris)."""
    jours = ("Lun.", "Mar.", "Mer.", "Jeu.", "Ven.", "Sam.", "Dim.")
    d = p["start"].astimezone(TZ_PARIS)
    return f"{jours[d.weekday()]} {d:%d/%m %H:%M} · {p['channel']}"

# ── .ics (RFC 5545) ──────────────────────────────────────────────────────

def _ics_escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
                .replace("\r\n", "\\n").replace("\n", "\\n"))

def _fold(line: str) -> str:
    """Lignes de 75 octets max, suite précédée d'une espace (RFC 5545 §3.1)."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode())
            cur = b""
        cur += b
    out.append(cur.decode())
    return "\r\n ".join(out)

def make_ics(p: dict, now: datetime | None = None, alarm_minutes: int = 15) -> bytes:
    fmt = "%Y%m%dT%H%M%SZ"
    now = now or datetime.now(tz=timezone.utc)
    uid = sha1(f"{p['ch_id']}|{p['start'].isoformat()}".encode()).hexdigest()[:20]
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MyEPG//Bot Programme TV//FR", "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:{uid}@myepg",
        f"DTSTAMP:{now.astimezone(timezone.utc):{fmt}}",
        f"DTSTART:{p['start'].astimezone(timezone.utc):{fmt}}",
        f"DTEND:{p['stop'].astimezone(timezone.utc):{fmt}}",
        f"SUMMARY:{_ics_escape(p['title'] + (' (' + p['episode'] + ')' if p.get('episode') else ''))}",
        f"LOCATION:{_ics_escape(p['channel'])}",
    ]
    if p.get("desc"):
        lines.append(f"DESCRIPTION:{_ics_escape(p['desc'])}")
    lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(p['title'])}",
              f"TRIGGER:-PT{alarm_minutes}M", "END:VALARM", "END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(_fold(l) for l in lines) + "\r\n").encode()

def ics_filename(p: dict) -> str:
    base = "".join(c if c.isalnum() else "-" for c in _strip_accents(p["title"]))[:40].strip("-") or "programme"
    return f"{base}-{p['start'].astimezone(TZ_PARIS):%Y%m%d-%H%M}.ics"

# ── /calendrier <mot> ────────────────────────────────────────────────────

_CHOICES = "ics_choices"

async def calendrier(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pays, mot = split_country(context.args or [])
    if len(_norm(mot)) < 2:
        await update.message.reply_text(
            "Usage : `/calendrier [pays] <titre>`\nEx: `/calendrier ligue des champions`, "
            "`/calendrier gb darts`\nJe te propose les prochaines diffusions à ajouter à ton agenda\\.",
            parse_mode="MarkdownV2")
        return
    await load_epg(pays)
    found = find_upcoming(pays, mot, limit=5)
    if not found:
        await update.message.reply_text(
            f"❌ Aucune diffusion à venir de *{sanitize_md(mot)}* {sanitize_md(EPG_SOURCES[pays]['label'])}\\.",
            parse_mode="MarkdownV2")
        return
    context.user_data[_CHOICES] = [(pays, p["ch_id"], p["start_raw"]) for p in found]
    lignes = [f"{i}\\. {sanitize_md(describe(p))}\n   {sanitize_md(p['title'])}{badges(p)}"
              for i, p in enumerate(found, 1)]
    boutons = [InlineKeyboardButton(f"📅 {i}", callback_data=f"ics:{i - 1}") for i in range(1, len(found) + 1)]
    await update.message.reply_text(
        "📅 *Ajouter à l'agenda* — choisis la diffusion :\n\n" + "\n".join(lignes),
        parse_mode="MarkdownV2", reply_markup=InlineKeyboardMarkup([boutons]))

async def callback_ics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    choices = context.user_data.get(_CHOICES) or []
    i = int(query.data.split(":", 1)[1])
    if i >= len(choices):
        await query.message.reply_text("⚠️ Choix expiré : relance /calendrier.")
        return
    pays, cid, start_raw = choices[i]
    await load_epg(pays)
    prog = next((p for p in get_epg_index(pays).get(cid, []) if p.get("start") == start_raw), None)
    if prog is None:
        await query.message.reply_text("⚠️ Programme introuvable (EPG mis à jour) : relance /calendrier.")
        return
    title = clean_title(prog.findtext("title", default=""))
    desc  = prog.findtext("desc") or ""
    p = {"start": parse_xmltv_time(prog.get("start")), "stop": parse_xmltv_time(prog.get("stop")),
         "title": title, "desc": clean_desc(desc, title), "ch_id": cid,
         "channel": clean_name(get_epg_channels(pays).get(cid, cid)), "episode": episode_label(prog)}
    await query.message.reply_document(
        document=BytesIO(make_ics(p)), filename=ics_filename(p),
        caption=f"📅 {p['title']} — {describe(p)}\nOuvre le fichier pour l'ajouter à ton agenda (rappel 15 min avant).")

# ── Mode inline : @bot [gb] <mot> ────────────────────────────────────────
# À activer une fois auprès de @BotFather : /setinline.

async def inline_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    iq = update.inline_query
    pays, mot = split_country(iq.query.split())
    if len(_norm(mot)) < 2:
        await iq.answer([], cache_time=60)
        return
    try:
        await load_epg(pays)
        found = find_upcoming(pays, mot, limit=20)
    except Exception:
        logger.exception("Erreur inline_query")
        found = []
    results = []
    for p in found:
        quand = describe(p)
        texte = f"📺 {p['title']}{badges(p)}\n🕐 {quand}"
        if p.get("desc"):
            texte += f"\n📝 {p['desc']}"
        results.append(InlineQueryResultArticle(
            id=sha1(f"{p['ch_id']}|{p['start_raw']}".encode()).hexdigest()[:32],
            title=f"{p['title']}{badges(p)}",
            description=quand,
            input_message_content=InputTextMessageContent(texte[:4000]),
        ))
    await iq.answer(results, cache_time=60)
