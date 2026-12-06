import asyncio
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

from builders import (
    normalize_discipline, match_discipline, live_filter_kind, split_live_keyword,
    build_sport_results, build_maintenant_sport,
)
from utils import badges

FIXED_NOW     = datetime(2024, 1, 1, 18, 0, 0, tzinfo=ZoneInfo("Europe/Paris"))
FIXED_UTC_NOW = datetime(2024, 1, 1, 17, 0, 0, tzinfo=timezone.utc)
CH_SPORT_TEST = ["beINSPORTS1.fr", "RMCSport1.fr", "EUROSPORT1.fr", "CANAL+SPORT360.fr"]

# Tous en cours à 17:00 UTC et dans la fenêtre sport du jour (06h-00h Paris).
XML = """<tv>
  <channel id="beINSPORTS1.fr"><display-name>beIN SPORTS 1</display-name></channel>
  <channel id="RMCSport1.fr"><display-name>RMC Sport 1</display-name></channel>
  <channel id="EUROSPORT1.fr"><display-name>Eurosport 1</display-name></channel>
  <channel id="CANAL+SPORT360.fr"><display-name>Canal+ Sport 360</display-name></channel>
  <programme start="20240101163000 +0000" stop="20240101190000 +0000" channel="beINSPORTS1.fr">
    <title>Ligue 1 : PSG - OM</title><category>Football</category>
  </programme>
  <programme start="20240101163000 +0000" stop="20240101190000 +0000" channel="RMCSport1.fr">
    <title>Champions Cup</title><desc>Rugby à XV : Toulouse - Leinster, phase de poules.</desc>
  </programme>
  <programme start="20240101163000 +0000" stop="20240101190000 +0000" channel="EUROSPORT1.fr">
    <title>Tennis : Open d'Australie</title><live/>
  </programme>
  <programme start="20240101163000 +0000" stop="20240101190000 +0000" channel="CANAL+SPORT360.fr">
    <title>Formule 1 : Grand Prix d'Abou Dhabi</title><live/>
  </programme>
</tv>"""


def root():
    return ET.fromstring(XML)


def sport_results(discipline, only_live=False):
    with patch("builders.now_paris", return_value=FIXED_NOW), \
         patch("builders.datetime") as mock_dt:
        mock_dt.now.return_value = FIXED_UTC_NOW
        results, _, _ = build_sport_results(root(), 0, ch_list=CH_SPORT_TEST,
                                            discipline=discipline, only_live=only_live)
    return results


def sport(discipline, only_live=False):
    return sorted(r["ch_id"] for r in sport_results(discipline, only_live))


def live(filtre):
    with patch("builders.datetime") as mock_dt, \
         patch.dict("builders.CH_SPORT_BY_COUNTRY", {"fr": CH_SPORT_TEST}):
        mock_dt.now.return_value = FIXED_UTC_NOW
        return sorted(r["ch_id"] for r in build_maintenant_sport(root(), filtre=filtre))


class TestNormalizeDiscipline:
    def test_accents_case_spaces(self):
        assert normalize_discipline("  Équitation ") == "equitation"
        assert normalize_discipline("Formule 1") == "formule1"

    def test_empty_and_punctuation_only(self):
        assert normalize_discipline("") == ""
        assert normalize_discipline(None) == ""
        assert normalize_discipline("!!!") == ""

    def test_fits_in_callback_data(self):
        cb = f"sport_gb:6:{normalize_discipline('x' * 200)}:d"
        assert len(cb.encode()) <= 64


class TestMatchDiscipline:
    def _prog(self, cat=None):
        p = ET.Element("programme")
        if cat:
            ET.SubElement(p, "category").text = cat
        return p

    def test_matches_title_desc_and_category(self):
        assert match_discipline(self._prog(), "Tennis : Open", "", "tennis")
        assert match_discipline(self._prog(), "Champions Cup", "Rugby à XV", "rugby")
        assert match_discipline(self._prog("Football"), "Ligue 1 : PSG - OM", "", "foot")

    def test_f1_alias(self):
        assert match_discipline(self._prog(), "Formule 1 : Grand Prix", "", "f1")

    def test_foot_excludes_american_football(self):
        assert not match_discipline(self._prog(), "Football américain : NFL", "", "foot")
        assert not match_discipline(self._prog(), "NFL", "American football", "football")
        # …sauf si du vrai football est aussi mentionné
        assert match_discipline(self._prog("Football"), "Football américain", "", "foot")

    def test_no_match(self):
        assert not match_discipline(self._prog("Football"), "Ligue 1", "", "tennis")


class TestSportWithDiscipline:
    def test_no_discipline_returns_all(self):
        assert len(sport(None)) == 4

    def test_filters_by_discipline(self):
        assert sport("tennis") == ["EUROSPORT1.fr"]
        assert sport("rugby") == ["RMCSport1.fr"]          # via la description
        assert sport("foot") == ["beINSPORTS1.fr"]         # via la catégorie
        assert sport("f1") == ["CANAL+SPORT360.fr"]        # alias

    def test_unknown_discipline_returns_nothing(self):
        assert sport("curling") == []


class TestLiveFilter:
    def test_kind(self):
        assert live_filter_kind(None) is None
        assert live_filter_kind("BEIN") == "channels"
        assert live_filter_kind("tennis") == "discipline"

    def test_channel_groups(self):
        assert live("canal") == ["CANAL+SPORT360.fr"]
        assert live("bein") == ["beINSPORTS1.fr"]        # ignoré avant : affichait tout
        assert live("rmc") == ["RMCSport1.fr"]
        assert live("eurosport") == ["EUROSPORT1.fr"]

    def test_discipline(self):
        assert live("tennis") == ["EUROSPORT1.fr"]
        assert live("Rugby") == ["RMCSport1.fr"]

    def test_no_filter_returns_all(self):
        assert len(live(None)) == 4


class TestCallbackSport:
    """Le callback_data porte la discipline : sport_<pays>:<jour>[:<discipline>]."""

    def _run(self, data):
        import callbacks
        query = MagicMock()
        query.data = data
        query.answer = AsyncMock()
        query.edit_message_text = AsyncMock()
        update = MagicMock(callback_query=query)
        with patch.object(callbacks, "load_epg", AsyncMock(return_value=root())), \
             patch.object(callbacks, "build_sport_results",
                          return_value=([{"x": 1}], "Lundi", FIXED_UTC_NOW)) as build, \
             patch.object(callbacks, "send_type_blocs", AsyncMock()) as send:
            asyncio.run(callbacks.callback_sport(update, MagicMock()))
        return build, send, query

    def test_without_discipline(self):
        build, send, _ = self._run("sport_gb:2")
        args, kwargs = build.call_args
        assert args[1] == 2 and kwargs["country"] == "gb" and kwargs["discipline"] is None

    def test_with_discipline(self):
        build, send, _ = self._run("sport_fr:0:tennis")
        assert build.call_args.kwargs["discipline"] == "tennis"
        assert "tennis" in send.call_args.kwargs["header"]

    def test_no_result_message_mentions_discipline(self):
        import callbacks
        query = MagicMock(data="sport_fr:0:curling", answer=AsyncMock(), edit_message_text=AsyncMock())
        with patch.object(callbacks, "load_epg", AsyncMock(return_value=root())), \
             patch.object(callbacks, "build_sport_results", return_value=([], "Lundi", FIXED_UTC_NOW)), \
             patch.object(callbacks, "send_type_blocs", AsyncMock()) as send:
            asyncio.run(callbacks.callback_sport(MagicMock(callback_query=query), MagicMock()))
        send.assert_not_called()
        assert "curling" in query.edit_message_text.call_args.args[0]


class TestDirect:
    """Badge 📡 Direct (balise XMLTV <live/>) et filtre « direct »."""

    def test_badges(self):
        assert badges({}) == ""
        assert badges({"new": True}) == " 🆕"
        assert badges({"live": True}) == " 📡 Direct"
        assert badges({"new": True, "live": True}) == " 🆕 📡 Direct"

    def test_split_live_keyword(self):
        assert split_live_keyword(["darts", "direct"]) == (["darts"], True)
        assert split_live_keyword(["Live"]) == ([], True)
        assert split_live_keyword(["en", "direct"]) == (["en"], True)
        assert split_live_keyword(["tennis"]) == (["tennis"], False)
        assert split_live_keyword([]) == ([], False)

    def test_live_filter_kind(self):
        assert live_filter_kind("direct") == "live"
        assert live_filter_kind("LIVE") == "live"

    def test_results_carry_live_flag(self):
        live_flags = {r["ch_id"]: r["live"] for r in sport_results(None)}
        assert live_flags == {
            "beINSPORTS1.fr": False, "RMCSport1.fr": False,
            "EUROSPORT1.fr": True, "CANAL+SPORT360.fr": True,
        }

    def test_sport_only_live(self):
        assert sport(None, only_live=True) == ["CANAL+SPORT360.fr", "EUROSPORT1.fr"]
        assert sport("tennis", only_live=True) == ["EUROSPORT1.fr"]
        assert sport("rugby", only_live=True) == []

    def test_live_direct_filter(self):
        assert live("direct") == ["CANAL+SPORT360.fr", "EUROSPORT1.fr"]

    def test_live_results_carry_live_flag(self):
        with patch("builders.datetime") as mock_dt, \
             patch.dict("builders.CH_SPORT_BY_COUNTRY", {"fr": CH_SPORT_TEST}):
            mock_dt.now.return_value = FIXED_UTC_NOW
            res = build_maintenant_sport(root())
        assert {r["ch_id"] for r in res if r["live"]} == {"CANAL+SPORT360.fr", "EUROSPORT1.fr"}


class TestCallbackSportDirect:
    def _run(self, data, results=([{"x": 1}], "Lundi", FIXED_UTC_NOW)):
        import callbacks
        query = MagicMock(data=data, answer=AsyncMock(), edit_message_text=AsyncMock())
        with patch.object(callbacks, "load_epg", AsyncMock(return_value=root())), \
             patch.object(callbacks, "build_sport_results", return_value=results) as build, \
             patch.object(callbacks, "send_type_blocs", AsyncMock()) as send:
            asyncio.run(callbacks.callback_sport(MagicMock(callback_query=query), MagicMock()))
        return build, send, query

    def test_direct_without_discipline(self):
        build, send, _ = self._run("sport_gb:0::d")
        kw = build.call_args.kwargs
        assert kw["only_live"] is True and kw["discipline"] is None
        assert "directs" in send.call_args.kwargs["header"]

    def test_direct_with_discipline(self):
        build, _, _ = self._run("sport_gb:1:darts:d")
        kw = build.call_args.kwargs
        assert kw["only_live"] is True and kw["discipline"] == "darts"

    def test_not_direct_by_default(self):
        build, _, _ = self._run("sport_gb:1:darts")
        assert build.call_args.kwargs["only_live"] is False

    def test_no_live_result_message(self):
        _, send, query = self._run("sport_fr:0::d", results=([], "Lundi", FIXED_UTC_NOW))
        send.assert_not_called()
        msg = query.edit_message_text.call_args.args[0]
        assert "direct" in msg and "sans `direct`" in msg


class TestSportCommandDirect:
    def _run(self, args):
        import handlers_public
        msg = MagicMock(reply_text=AsyncMock())
        update = MagicMock(message=msg, effective_message=msg)
        ctx = MagicMock(args=args)
        asyncio.run(handlers_public.sport(update, ctx))
        kb = msg.reply_text.call_args.kwargs["reply_markup"]
        return [b.callback_data for row in kb.inline_keyboard for b in row]

    def test_direct_suffix(self):
        assert self._run(["gb", "darts", "direct"])[0] == "sport_gb:0:darts:d"
        assert self._run(["direct"])[0] == "sport_fr:0::d"
        assert self._run(["gb", "darts"])[0] == "sport_gb:0:darts"
        assert self._run([])[0] == "sport_fr:0"


class TestLiveCountry:
    """#109 : /live et /maintenant sport pour le Royaume-Uni."""

    XML_GB = """<tv>
      <channel id="SkySportsF1.uk"><display-name>Sky Sports F1</display-name></channel>
      <channel id="TNTSports1.uk"><display-name>TNT Sports 1</display-name></channel>
      <programme start="20240101163000 +0000" stop="20240101190000 +0000" channel="SkySportsF1.uk">
        <title>PDC World Darts Championship</title><live/>
      </programme>
      <programme start="20240101163000 +0000" stop="20240101190000 +0000" channel="TNTSports1.uk">
        <title>Premiership Rugby</title>
      </programme>
    </tv>"""

    def _gb(self, filtre=None, only_live=False):
        with patch("builders.datetime") as mock_dt:
            mock_dt.now.return_value = FIXED_UTC_NOW
            res = build_maintenant_sport(ET.fromstring(self.XML_GB), filtre=filtre,
                                         country="gb", only_live=only_live)
        return sorted(r["ch_id"] for r in res)

    def test_gb_channels(self):
        assert self._gb() == ["SkySportsF1.uk", "TNTSports1.uk"]

    def test_gb_groups(self):
        assert self._gb("sky") == ["SkySportsF1.uk"]
        assert self._gb("tnt") == ["TNTSports1.uk"]

    def test_discipline_plus_direct(self):
        assert self._gb("darts", only_live=True) == ["SkySportsF1.uk"]
        assert self._gb("rugby", only_live=True) == []
        assert self._gb("direct") == ["SkySportsF1.uk"]

    def test_parse_live_args(self):
        from handlers_public import parse_live_args
        assert parse_live_args([]) == ("fr", None, False)
        assert parse_live_args(["gb", "darts", "direct"]) == ("gb", "darts", True)
        assert parse_live_args(["direct"]) == ("fr", None, True)
        assert parse_live_args(["GB", "Sky"]) == ("gb", "sky", False)
        assert parse_live_args(["formule", "1"]) == ("fr", "formule 1", False)

    def test_live_command_loads_country(self):
        import handlers_public
        msg = MagicMock(edit_text=AsyncMock())
        update = MagicMock()
        update.message.reply_text = AsyncMock(return_value=msg)
        with patch.object(handlers_public, "load_epg", AsyncMock(return_value=None)) as load, \
             patch.object(handlers_public, "build_maintenant_sport", return_value=[]) as build:
            asyncio.run(handlers_public.live(update, MagicMock(args=["gb", "darts", "direct"])))
        load.assert_awaited_once_with("gb")
        assert build.call_args.kwargs == {"filtre": "darts", "country": "gb", "only_live": True}
        assert "🇬🇧" in msg.edit_text.call_args.args[0] and "DARTS, DIRECT" in msg.edit_text.call_args.args[0]
