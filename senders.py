# ============================================================
# SENDERS — Formatage & envoi des messages Telegram
# ============================================================

from datetime import datetime, timezone
from collections import defaultdict

from config import TZ_PARIS, CH_TNT_FR
from utils import sanitize_md, clean_name, badges
from tmdb import tmdb_tag

def markdown_fns(query) -> dict:
    """{edit_fn, send_fn} MarkdownV2 liés à un callback_query (pour send_*_blocs)."""
    return {
        "edit_fn": lambda t, **kw: query.edit_message_text(t, parse_mode="MarkdownV2", **kw),
        "send_fn": lambda t, **kw: query.message.reply_text(t, parse_mode="MarkdownV2", **kw),
    }

_SEP = "━━━━━━━━━━━━━"

def format_programme(prog: dict) -> str:
    """Formate un programme dict pour affichage Telegram."""
    now      = datetime.now(tz=timezone.utc)
    h_start  = prog["start"].astimezone(TZ_PARIS).strftime("%H:%M")
    h_stop   = prog["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
    en_cours = "🔴 " if prog["start"] <= now < prog["stop"] else ""
    new_tag  = badges(prog)
    texte    = f"{en_cours}*{h_start}–{h_stop}*  {sanitize_md(prog['title'])}{new_tag}\n"
    if prog.get("cat"):
        texte += f"   📂 _{sanitize_md(prog['cat'])}_\n"
    if prog.get("desc"):
        texte += f"   📝 {sanitize_md(prog['desc'])}\n"
    return texte

async def send_soir_blocs(results, channels, jour_label, now_utc, send_fn, edit_fn):
    """Envoie les résultats soirée par bloc de chaînes."""
    if not results:
        await edit_fn(f"❌ Aucun programme de soirée trouvé pour la TNT \\({jour_label}\\)\\.")
        return
    
    ch_order = {ch: i for i, ch in enumerate(CH_TNT_FR)}
    results.sort(key=lambda x: (ch_order.get(x["ch_id"], 99), x["start"]))
    grouped  = defaultdict(list)
    for r in results:
        grouped[r["ch_id"]].append(r)
    
    lines = []
    for ch_id in CH_TNT_FR:
        if ch_id not in grouped:
            continue
        nom     = sanitize_md(clean_name(channels.get(ch_id, ch_id)))
        bloc_ch = f"{_SEP}\n📺 *{nom}*\n"
        for r in grouped[ch_id]:
            h_start  = r["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h_stop   = r["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            en_cours = "🔴 " if r["start"] <= now_utc < r["stop"] else ""
            new_tag  = badges(r)
            bloc_ch += f"{en_cours}{h_start}–{h_stop}  {sanitize_md(r['title'])}{new_tag}\n"
            if r.get("desc"):
                bloc_ch += f"   📝 {sanitize_md(r['desc'])}\n"
        lines.append(bloc_ch)
    
    bloc  = f"🌃 *Programme TV de la soirée*\n📅 {jour_label} – 19h à 00h – TNT FR\n\n"
    first = True
    for line in lines:
        if len(bloc) + len(line) > 4000:
            if first:
                await edit_fn(bloc)
                first = False
            else:
                await send_fn(bloc)
            bloc = ""
        bloc += line + "\n"
    if bloc.strip():
        if first:
            await edit_fn(bloc)
        else:
            await send_fn(bloc)

async def send_type_blocs(results, jour_label, now_utc, header: str,
                          edit_fn, send_fn, ch_order_list: list = None):
    """Envoie les résultats filtrés (films, séries, sport) par bloc."""
    if not results:
        await edit_fn(f"❌ Aucun résultat trouvé pour le {jour_label}\\.")
        return
    
    ref_list = ch_order_list or CH_TNT_FR
    ch_order = {ch: i for i, ch in enumerate(ref_list)}
    results.sort(key=lambda x: (ch_order.get(x["ch_id"], 99), x["start"]))
    grouped     = defaultdict(list)
    for r in results:
        grouped[r["ch_id"]].append(r)
    
    ordered_ids = [ch for ch in ref_list if ch in grouped]
    extras      = sorted([ch for ch in grouped if ch not in ch_order],
                         key=lambda c: grouped[c][0]["start"])
    ordered_ids += extras
    
    lines = []
    for ch_id in ordered_ids:
        nom     = sanitize_md(grouped[ch_id][0]["channel"])
        bloc_ch = f"{_SEP}\n📺 *{nom}*\n"
        for r in grouped[ch_id]:
            h_start  = r["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h_stop   = r["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            en_cours = "🔴 " if r["start"] <= now_utc < r["stop"] else ""
            ph_tag   = " ⚠️" if r.get("placeholder") else ""
            new_tag  = badges(r) + sanitize_md(tmdb_tag(r))
            bloc_ch += f"{en_cours}{h_start}–{h_stop}  {sanitize_md(r['title'])}{ph_tag}{new_tag}  _{r['duree']}_\n"
            if r.get("desc") and not r.get("placeholder"):
                bloc_ch += f"   📝 {sanitize_md(r['desc'])}\n"
        lines.append(bloc_ch)
    
    bloc  = f"{header}\n📅 {jour_label}\n\n"
    first = True
    for line in lines:
        if len(bloc) + len(line) > 4000:
            if first:
                await edit_fn(bloc)
                first = False
            else:
                await send_fn(bloc)
            bloc = ""
        bloc += line + "\n"
    if bloc.strip():
        if first:
            await edit_fn(bloc)
        else:
            await send_fn(bloc)

# Au-delà, on tronque : 7 jours sans filtre fin inonderaient la conversation.
WEEK_MAX_MESSAGES = 6

def _week_lines(days, now_utc) -> list[tuple[str, int]]:
    """Lignes de la vue semaine → [(texte, nb_programmes)].

    Un même programme diffusé sur plusieurs chaînes (même horaire, même titre)
    tient en une seule entrée qui liste les chaînes.
    """
    lines = []
    for jour_label, results in days:
        merged = {}
        for r in sorted(results, key=lambda x: (x["start"], x["title"])):
            key = (r["start"], r["stop"], r["title"])
            if key in merged:
                if r["channel"] not in merged[key]["channels"]:
                    merged[key]["channels"].append(r["channel"])
            else:
                merged[key] = {**r, "channels": [r["channel"]]}
        lines.append((f"{_SEP}\n📅 *{sanitize_md(jour_label)}*", 0))
        for r in merged.values():
            h_start  = r["start"].astimezone(TZ_PARIS).strftime("%H:%M")
            h_stop   = r["stop"].astimezone(TZ_PARIS).strftime("%H:%M")
            en_cours = "🔴 " if r["start"] <= now_utc < r["stop"] else ""
            ph_tag   = " ⚠️" if r.get("placeholder") else ""
            chaines  = sanitize_md(", ".join(r["channels"]))
            lines.append((
                f"{en_cours}{h_start}–{h_stop}  {sanitize_md(r['title'])}{ph_tag}{badges(r)}  "
                f"_{r['duree']}_\n   📺 {chaines}",
                1,
            ))
    return lines

async def send_week_blocs(days, now_utc, header: str, edit_fn, send_fn,
                          max_messages: int = WEEK_MAX_MESSAGES):
    """Envoie la vue « 7 prochains jours » : jour par jour, chronologique, sans descriptions."""
    lines    = _week_lines(days, now_utc)
    total    = sum(n for _, n in lines)
    messages = []                      # [(texte, nb_programmes)]
    bloc, count = f"{header} — {total} programme\\(s\\)\n", 0
    for text, n in lines:
        if len(bloc) + len(text) > 3900:
            messages.append((bloc, count))
            bloc, count = "", 0
        bloc  += text + "\n"
        count += n
    if bloc.strip():
        messages.append((bloc, count))

    if len(messages) > max_messages:
        messages = messages[:max_messages]
        reste    = total - sum(n for _, n in messages)
        text, n  = messages[-1]
        messages[-1] = (
            text + f"\n… et {reste} programme\\(s\\) de plus\\. "
                   f"Choisis un jour précis ou affine avec une discipline\\.",
            n,
        )
    for i, (text, _) in enumerate(messages):
        await (edit_fn if i == 0 else send_fn)(text)
