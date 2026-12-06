"""/calendrier .ics (#112), mode inline (#111), anti-flood (#56)."""
import asyncio
import gzip
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import ApplicationHandlerStop

import epg_loader
import partage
import rate_limit

NOW = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)
XML = ('<tv><channel id="TF1.fr"><display-name>TF1</display-name></channel>'
       '<channel id="CANAL+SPORT360.fr"><display-name>CANAL+ SPORT 360</display-name></channel>'
       '<programme start="20261206183000 +0000" stop="20261206190000 +0000" channel="TF1.fr"><title>Fini</title></programme>'
       '<programme start="20261206200000 +0000" stop="20261206220000 +0000" channel="CANAL+SPORT360.fr">'
       '<title>Ligue des Champions : PSG, Bayern</title><desc>Match; en direct</desc><live/></programme>'
       '<programme start="20261207200000 +0000" stop="20261207220000 +0000" channel="TF1.fr">'
       '<title>Ligue des champions - le mag</title><episode-num>S2 E3</episode-num></programme>'
       '</tv>')


@pytest.fixture
def epg():
    epg_loader.reset_cache()
    epg_loader._cache["fr"].update(epg_loader._parse_and_index(gzip.compress(XML.encode())))
    epg_loader._cache["fr"]["loaded_at"] = 9e18
    yield
    epg_loader.reset_cache()


class TestFindUpcoming:
    def test_matches_future_sorted(self, epg):
        found = partage.find_upcoming("fr", "ligue des champions", now=NOW)
        assert [p["ch_id"] for p in found] == ["CANAL+SPORT360.fr", "TF1.fr"]
        assert found[0]["live"] and found[1]["episode"] == "S2E3"

    def test_ended_excluded_and_short_query(self, epg):
        assert partage.find_upcoming("fr", "fini", now=NOW) == []
        assert partage.find_upcoming("fr", "l", now=NOW) == []

    def test_split_country(self):
        assert partage.split_country(["gb", "darts"]) == ("gb", "darts")
        assert partage.split_country(["tennis", "open"]) == ("fr", "tennis open")


class TestIcs:
    def _p(self, **kw):
        p = {"start": NOW, "stop": NOW.replace(hour=21), "title": "PSG, Bayern; finale",
             "desc": "Ligne 1\nLigne 2 " + "é" * 60, "channel": "CANAL+", "ch_id": "C.fr", "episode": "S1E2"}
        p.update(kw)
        return p

    def test_structure_and_escaping(self):
        ics = partage.make_ics(self._p(), now=NOW).decode()
        assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
        assert "DTSTART:20261206T190000Z" in ics and "DTEND:20261206T210000Z" in ics
        assert "SUMMARY:PSG\\, Bayern\\; finale (S1E2)" in ics
        assert "TRIGGER:-PT15M" in ics and "\\n" in ics

    def test_lines_folded_to_75_octets(self):
        ics = partage.make_ics(self._p(), now=NOW)
        assert all(len(l) <= 75 for l in ics.split(b"\r\n"))
        unfolded = ics.decode().replace("\r\n ", "")
        assert "é" * 60 in unfolded

    def test_uid_stable(self):
        a = partage.make_ics(self._p(), now=NOW)
        b = partage.make_ics(self._p(), now=NOW.replace(minute=5))
        uid = lambda x: [l for l in x.split(b"\r\n") if l.startswith(b"UID:")][0]
        assert uid(a) == uid(b)

    def test_filename(self):
        assert partage.ics_filename(self._p(title="Équipe : J1/2")) == "Equipe---J1-2-20261206-2000.ics"


class TestCalendrierFlow:
    def test_command_then_callback_sends_ics(self, epg):
        ud = {}
        msg = MagicMock(reply_text=AsyncMock())
        with patch("partage.datetime") as dt:
            dt.now.return_value = NOW
            asyncio.run(partage.calendrier(MagicMock(message=msg), MagicMock(args=["ligue", "des", "champions"], user_data=ud)))
        kb = msg.reply_text.call_args.kwargs["reply_markup"].inline_keyboard[0]
        assert [b.callback_data for b in kb] == ["ics:0", "ics:1"]
        q = MagicMock(data="ics:0", answer=AsyncMock())
        q.message.reply_document = AsyncMock()
        asyncio.run(partage.callback_ics(MagicMock(callback_query=q), MagicMock(user_data=ud)))
        kw = q.message.reply_document.call_args.kwargs
        assert kw["filename"].endswith(".ics") and b"SUMMARY:Ligue des Champions" in kw["document"].getvalue()

    def test_expired_choice(self):
        q = MagicMock(data="ics:3", answer=AsyncMock())
        q.message.reply_text = AsyncMock()
        asyncio.run(partage.callback_ics(MagicMock(callback_query=q), MagicMock(user_data={})))
        assert "expiré" in q.message.reply_text.call_args.args[0]


class TestInline:
    def test_results(self, epg):
        iq = MagicMock(query="ligue des champions", answer=AsyncMock())
        with patch("partage.datetime") as dt:
            dt.now.return_value = NOW
            asyncio.run(partage.inline_query(MagicMock(inline_query=iq), MagicMock()))
        results = iq.answer.call_args.args[0]
        assert len(results) == 2 and "📡 Direct" in results[0].title
        assert len({r.id for r in results}) == 2 and all(len(r.id) <= 64 for r in results)

    def test_short_query_empty(self):
        iq = MagicMock(query="a", answer=AsyncMock())
        asyncio.run(partage.inline_query(MagicMock(inline_query=iq), MagicMock()))
        assert iq.answer.call_args.args[0] == []


class TestRateLimit:
    def setup_method(self):
        rate_limit.reset()

    def test_allow_window(self):
        for i in range(rate_limit.MAX_CALLS):
            assert rate_limit.allow(1, now=100 + i)
        assert not rate_limit.allow(1, now=110)
        assert rate_limit.allow(2, now=110)                          # autre utilisateur
        assert rate_limit.allow(1, now=100 + rate_limit.PERIOD + 1)  # fenêtre glissée

    def _update(self, uid, text="/sport"):
        msg = MagicMock(text=text, reply_text=AsyncMock())
        u = MagicMock(message=msg, callback_query=None)
        u.effective_user.id = uid
        return u, msg

    def test_blocks_and_warns_once(self):
        u, msg = self._update(77)
        for _ in range(rate_limit.MAX_CALLS):
            asyncio.run(rate_limit.rate_limit(u, MagicMock()))
        for _ in range(3):
            with pytest.raises(ApplicationHandlerStop):
                asyncio.run(rate_limit.rate_limit(u, MagicMock()))
        assert msg.reply_text.call_count == 1

    def test_admin_and_plain_text_not_limited(self):
        admin, _ = self._update(rate_limit.ADMIN_USER_ID)
        plain, _ = self._update(78, text="bonjour")
        for _ in range(rate_limit.MAX_CALLS * 2):
            asyncio.run(rate_limit.rate_limit(admin, MagicMock()))
            asyncio.run(rate_limit.rate_limit(plain, MagicMock()))
