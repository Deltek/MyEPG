"""/favoris (#50) et /alerte (#51)."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from telegram.error import Forbidden

import alertes
import favoris
from alertes import matches_for, format_alert
from utils import normalize_text as normalize

NOW = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)


def cmd(module_fn, args, user_data):
    msg = MagicMock(reply_text=AsyncMock())
    ctx = MagicMock(args=args, user_data=user_data)
    asyncio.run(module_fn(MagicMock(message=msg), ctx))
    return msg.reply_text.call_args.args[0]


class TestFavoris:
    def test_add_remove_list(self):
        ud = {}
        with patch.object(favoris, "channel_label", side_effect=lambda c: c):
            assert "ajoutée" in cmd(favoris.favoris, ["ajouter", "tf1"], ud)
            assert "déjà" in cmd(favoris.favoris, ["ajouter", "TF1"], ud)
            assert ud["favoris"] == ["TF1.fr"]
            assert "TF1" in cmd(favoris.favoris, ["liste"], ud)
            assert "retirée" in cmd(favoris.favoris, ["supprimer", "tf1"], ud)
            assert ud["favoris"] == []

    def test_unknown_channel_suggests(self):
        txt = cmd(favoris.favoris, ["ajouter", "tf"], {})
        assert "introuvable" in txt and "Suggestions" in txt

    def test_max(self):
        ud = {"favoris": [f"C{i}.fr" for i in range(favoris.MAX_FAVORIS)]}
        assert favoris.add_favori(ud, "TF1.fr") == "full"

    def test_empty_summary_shows_usage(self):
        assert "Aucun favori" in cmd(favoris.favoris, [], {})

    def test_summary(self):
        progs = [{"start": NOW - timedelta(minutes=10), "stop": NOW + timedelta(minutes=50),
                  "title": "JT", "new": False, "live": True},
                 {"start": NOW + timedelta(minutes=50), "stop": NOW + timedelta(hours=2),
                  "title": "Film", "new": True, "live": False}]
        with patch.object(favoris, "load_epg", AsyncMock(return_value=None)), \
             patch.object(favoris, "get_programmes_for_channel", return_value=progs), \
             patch.object(favoris, "channel_label", return_value="TF1"), \
             patch("favoris.datetime") as dt:
            dt.now.return_value = NOW
            txt = asyncio.run(favoris.build_favoris_text(["TF1.fr", "BBCOne.uk"]))
        assert txt.count("📺 *TF1*") == 2 and "🔴 " in txt and "📡 Direct" in txt and "🆕" in txt


class TestAlerteCommand:
    def test_add_list_remove(self):
        ud = {}
        assert "activée" in cmd(alertes.alerte, ["Ligue", "des", "Champions"], ud)
        assert ud["alertes"] == ["ligue des champions"]
        assert "déjà" in cmd(alertes.alerte, ["ligue", "des", "champions"], ud)
        assert "ligue des champions" in cmd(alertes.lister_alertes, [], ud)
        assert "supprimée" in cmd(alertes.alerte, ["supprimer", "Ligue", "des", "champions"], ud)
        assert ud["alertes"] == []

    def test_too_short_and_max(self):
        assert "trop court" in cmd(alertes.alerte, ["f1"], {})
        ud = {"alertes": [f"mot{i}" for i in range(alertes.MAX_ALERTES)]}
        assert "maximum" in cmd(alertes.alerte, ["tennis"], ud)


def prog(title, minutes, cid="TF1.fr"):
    start = NOW + timedelta(minutes=minutes)
    return {"key": f"{cid}|{minutes}", "start": start, "title": title,
            "norm": normalize(title), "channel": cid}


class TestMatching:
    def test_accents_and_case(self):
        up = [prog("Équipe de France : match", 30), prog("JT", 10)]
        found = matches_for(["equipe de france"], up, {})
        assert [p["title"] for _, p in found] == ["Équipe de France : match"]

    def test_already_sent_skipped(self):
        up = [prog("Tennis", 30)]
        assert matches_for(["tennis"], up, {up[0]["key"]: 1.0}) == []

    def test_format(self):
        txt = format_alert([("tennis", prog("Tennis : finale", 35))], NOW)
        assert "(dans 35 min)" in txt and "Tennis : finale" in txt and "[tennis]" in txt


class TestCheckJob:
    def _ctx(self, user_data, fail=None):
        bot = MagicMock(send_message=AsyncMock(side_effect=fail))
        app = MagicMock(user_data=user_data)
        return MagicMock(application=app, bot=bot), bot, app

    def test_sends_once_and_marks_persistence(self):
        ud = {1: {"alertes": ["tennis"]}, 2: {"alertes": ["curling"]}, 3: {}}
        ctx, bot, app = self._ctx(ud)
        up = [prog("Tennis : finale", 30)]
        with patch.object(alertes, "upcoming_programmes", return_value=up):
            asyncio.run(alertes.check_alertes(ctx))
            asyncio.run(alertes.check_alertes(ctx))        # 2e passage : déjà signalé
        assert bot.send_message.call_count == 1
        assert bot.send_message.call_args.kwargs["chat_id"] == 1
        app.mark_data_for_update_persistence.assert_called_once_with(user_ids=[1])

    def test_blocked_user_alerts_cleared(self):
        ud = {1: {"alertes": ["tennis"]}}
        ctx, _, _ = self._ctx(ud, fail=Forbidden("blocked"))
        with patch.object(alertes, "upcoming_programmes", return_value=[prog("Tennis", 30)]):
            asyncio.run(alertes.check_alertes(ctx))
        assert ud[1]["alertes"] == []

    def test_upcoming_uses_only_cached_epg(self):
        import gzip, epg_loader
        xml = ('<tv><channel id="TF1.fr"><display-name>TF1</display-name></channel>'
               '<programme start="20261206193000 +0000" stop="20261206203000 +0000" channel="TF1.fr"><title>Tennis</title></programme>'
               '<programme start="20261206230000 +0000" stop="20261206233000 +0000" channel="TF1.fr"><title>Tard</title></programme>'
               '</tv>').encode()
        epg_loader.reset_cache()
        epg_loader._cache["fr"].update(epg_loader._parse_and_index(gzip.compress(xml)))
        try:
            up = alertes.upcoming_programmes(NOW)
        finally:
            epg_loader.reset_cache()
        assert [p["title"] for p in up] == ["Tennis"]       # GB non chargé : ignoré

    def test_schedule_without_job_queue(self):
        assert alertes.schedule(MagicMock(job_queue=None)) is False
        app = MagicMock()
        assert alertes.schedule(app) is True
        assert app.job_queue.run_repeating.call_args.kwargs["interval"] == alertes.INTERVAL
