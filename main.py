# ============================================================
# MAIN — Point d'entrée du bot
# ============================================================

import logging
from telegram import Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    TypeHandler, PicklePersistence, InlineQueryHandler
)

from config import BOT_TOKEN, DATA_DIR
from logger_utils import get_logger
from handlers_admin import (
    post_init, admin_panel, status, ping, version, refresh,
    resetcache, cache_info, stats, testepg, top_chaines, sante,
    logs, memoire, prochainexpire, nbusers, gc_collect
)
from handlers_public import (
    start, aide, maintenant, soir, prime, demain, nuit,
    film, series, sport, sporttnt, live, nouveautes,
    resume, soir5, doublons, trending, chaine, prochain, chaines, recherche,
    get_id
)
from callbacks import (
    callback_maintenant_country, callback_maintenant_chaine,
    callback_maintenant_all, callback_soir, callback_film,
    callback_series, callback_sport, callback_sporttnt, callback_nouveautes_day,
    callback_nouveautes, callback_list_chaines,
    callback_search_country, callback_search_page,
    callback_prime, callback_nuit, callback_admin_logs
)
from state import add_user, track_command
from error_handler import error_handler
from rate_limit import rate_limit
from broadcast import broadcast, callback_broadcast
from favoris import favoris
from partage import calendrier, callback_ics, inline_query
from navigation import semaine, callback_semaine, categorie, callback_categorie
import alertes

logger = get_logger()

# ──────────────────────────────────────────
# HANDLERS GLOBAUX
# ──────────────────────────────────────────
async def _track_user(update: Update, context):
    """Enregistre chaque utilisateur et compte les commandes (group=-1 : avant tout)."""
    if update.effective_user:
        add_user(update.effective_user.id)
    if update.message:
        track_command(update.message.text)

# ──────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────
def main():
    """Initialise et démarre le bot."""
    # Persistance (#57) : utilisateurs connus, compteurs, user_data (favoris,
    # alertes…) survivent aux redémarrages, donc aux déploiements.
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    persistence = PicklePersistence(filepath=DATA_DIR / "bot.pickle", update_interval=60)
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .persistence(persistence)
        .post_init(post_init)
        .build()
    )

    # ── Gestionnaire d'erreurs global ──
    app.add_error_handler(error_handler)

    # ── Tracking utilisateurs (group=-1 = avant tout) ──
    app.add_handler(TypeHandler(Update, _track_user), group=-1)
    # ── Anti-flood (group=-2 : avant même le comptage) ──
    app.add_handler(TypeHandler(Update, rate_limit), group=-2)

    # ── Commandes publiques ────────────────
    app.add_handler(CommandHandler("start",      start))
    app.add_handler(CommandHandler("aide",       aide))
    app.add_handler(CommandHandler("maintenant", maintenant))
    app.add_handler(CommandHandler("soir",       soir))
    app.add_handler(CommandHandler("prime",      prime))
    app.add_handler(CommandHandler("demain",     demain))
    app.add_handler(CommandHandler("nuit",       nuit))
    app.add_handler(CommandHandler("film",       film))
    app.add_handler(CommandHandler("series",     series))
    app.add_handler(CommandHandler("sport",      sport))
    app.add_handler(CommandHandler("sporttnt",   sporttnt))
    app.add_handler(CommandHandler("live",       live))
    app.add_handler(CommandHandler("nouveautes", nouveautes))
    app.add_handler(CommandHandler("resume",     resume))
    app.add_handler(CommandHandler("soir5",      soir5))
    app.add_handler(CommandHandler("doublons",   doublons))
    app.add_handler(CommandHandler("trending",   trending))
    app.add_handler(CommandHandler("chaine",     chaine))
    app.add_handler(CommandHandler("prochain",   prochain))
    app.add_handler(CommandHandler("chaines",    chaines))
    app.add_handler(CommandHandler("recherche",  recherche))
    app.add_handler(CommandHandler("id",         get_id))
    app.add_handler(CommandHandler("favoris",    favoris))
    app.add_handler(CommandHandler("calendrier", calendrier))
    app.add_handler(InlineQueryHandler(inline_query))
    app.add_handler(CommandHandler("semaine",    semaine))
    app.add_handler(CommandHandler("categorie",  categorie))
    app.add_handler(CommandHandler("alerte",     alertes.alerte))
    app.add_handler(CommandHandler("alertes",    alertes.lister_alertes))

    # ── Commandes admin ────────────────────
    app.add_handler(CommandHandler("admin",      admin_panel))
    app.add_handler(CommandHandler("status",     status))
    app.add_handler(CommandHandler("ping",       ping))
    app.add_handler(CommandHandler("version",    version))
    app.add_handler(CommandHandler("refresh",    refresh))
    app.add_handler(CommandHandler("resetcache", resetcache))
    app.add_handler(CommandHandler("cache",      cache_info))
    app.add_handler(CommandHandler("stats",      stats))
    app.add_handler(CommandHandler("testepg",    testepg))
    app.add_handler(CommandHandler("top",        top_chaines))
    app.add_handler(CommandHandler("sante",      sante))
    app.add_handler(CommandHandler("logs",       logs))
    app.add_handler(CommandHandler("memoire",    memoire))
    app.add_handler(CommandHandler("prochainexpire", prochainexpire))
    app.add_handler(CommandHandler("nbusers",    nbusers))
    app.add_handler(CommandHandler("gc",         gc_collect))
    app.add_handler(CommandHandler("broadcast",  broadcast))

    # ── Callbacks ─────────────────────────
    app.add_handler(CallbackQueryHandler(callback_maintenant_country, pattern=r"^now:[a-z]+$"))
    app.add_handler(CallbackQueryHandler(callback_maintenant_chaine,  pattern=r"^now_ch:"))
    app.add_handler(CallbackQueryHandler(callback_maintenant_all,     pattern=r"^now_all:"))
    app.add_handler(CallbackQueryHandler(callback_soir,               pattern=r"^soir:"))
    app.add_handler(CallbackQueryHandler(callback_prime,              pattern=r"^prime_"))
    app.add_handler(CallbackQueryHandler(callback_nuit,               pattern=r"^nuit:"))
    app.add_handler(CallbackQueryHandler(callback_film,               pattern=r"^film"))
    app.add_handler(CallbackQueryHandler(callback_series,             pattern=r"^series"))
    app.add_handler(CallbackQueryHandler(callback_sport,              pattern=r"^sport_"))
    app.add_handler(CallbackQueryHandler(callback_sporttnt,           pattern=r"^sporttnt:"))
    app.add_handler(CallbackQueryHandler(callback_nouveautes_day,     pattern=r"^nouveautes_day:"))
    app.add_handler(CallbackQueryHandler(callback_nouveautes,         pattern=r"^nouveautes:"))
    app.add_handler(CallbackQueryHandler(callback_list_chaines,       pattern=r"^list:"))
    app.add_handler(CallbackQueryHandler(callback_search_country,     pattern=r"^search:"))
    app.add_handler(CallbackQueryHandler(callback_search_page,        pattern=r"^search_page:"))
    app.add_handler(CallbackQueryHandler(callback_admin_logs,         pattern=r"^admin_logs:"))
    app.add_handler(CallbackQueryHandler(callback_broadcast,          pattern=r"^broadcast:"))
    app.add_handler(CallbackQueryHandler(callback_semaine,            pattern=r"^semaine:"))
    app.add_handler(CallbackQueryHandler(callback_ics,                pattern=r"^ics:\d+$"))
    app.add_handler(CallbackQueryHandler(callback_categorie,          pattern=r"^cat_"))

    alertes.schedule(app)

    logger.info("Bot Programme TV démarré.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
