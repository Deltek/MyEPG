"""/semaine <chaîne> (#55) et /categorie <type> (#53)."""
import asyncio
import xml.etree.ElementTree as ET
from unittest.mock import AsyncMock, MagicMock, patch

import navigation


def prog(cats):
    p = ET.Element("programme")
    for c in cats:
        ET.SubElement(p, "category").text = c
    return p


def reply(fn, args):
    msg = MagicMock(reply_text=AsyncMock())
    asyncio.run(fn(MagicMock(message=msg), MagicMock(args=args)))
    return msg.reply_text.call_args


class TestCategoryFilter:
    def test_partial_accents(self):
        keep = navigation.category_filter("documentaire")
        assert keep(prog(["Documentaire de société"]))
        assert not keep(prog(["Série"]))

    def test_aliases(self):
        keep = navigation.category_filter("jeunesse")
        assert keep(prog(["Dessin animé"])) and keep(prog(["Children's"]))
        assert navigation.category_filter("doc")(prog(["Documentary"]))

    def test_no_category(self):
        assert not navigation.category_filter("film")(prog([]))


class TestCommands:
    def test_semaine_keyboard(self):
        call = reply(navigation.semaine, ["tf1"])
        cbs = [b.callback_data for r in call.kwargs["reply_markup"].inline_keyboard for b in r]
        assert cbs[0] == "semaine:0:TF1.fr" and len(cbs) == 7
        assert all(len(c.encode()) <= 64 for c in cbs)

    def test_semaine_unknown(self):
        assert "introuvable" in reply(navigation.semaine, ["tfx1"]).args[0]

    def test_categorie_keyboard(self):
        call = reply(navigation.categorie, ["gb", "Comedy"])
        cbs = [b.callback_data for r in call.kwargs["reply_markup"].inline_keyboard for b in r]
        assert cbs[0] == "cat_gb:0:comedy"

    def test_categorie_list(self):
        with patch.object(navigation, "load_epg", AsyncMock()), \
             patch.object(navigation, "top_categories", return_value=[("Documentaire", 12)]):
            txt = reply(navigation.categorie, []).args[0]
        assert "Documentaire" in txt and "12" in txt


class TestCallbacks:
    def _query(self, data):
        return MagicMock(data=data, answer=AsyncMock(), edit_message_text=AsyncMock())

    def test_semaine_day(self):
        q = self._query("semaine:2:TF1.fr")
        with patch.object(navigation, "load_epg", AsyncMock(return_value=None)) as load, \
             patch.object(navigation, "build_type_results", return_value=([{"x": 1}], "Mardi", None)) as b, \
             patch.object(navigation, "send_type_blocs", AsyncMock()) as send:
            asyncio.run(navigation.callback_semaine(MagicMock(callback_query=q), MagicMock()))
        load.assert_awaited_once_with("fr")
        assert b.call_args.args[1] == 2 and b.call_args.kwargs["ch_set"] == {"TF1.fr"}
        assert b.call_args.kwargs["hour_start"] == 6 and b.call_args.kwargs["hour_end"] == 6
        assert send.call_args.kwargs["ch_order_list"] == ["TF1.fr"]

    def test_categorie_empty(self):
        q = self._query("cat_fr:0:curling")
        with patch.object(navigation, "load_epg", AsyncMock(return_value=None)), \
             patch.object(navigation, "build_type_results", return_value=([], "Lundi", None)), \
             patch.object(navigation, "send_type_blocs", AsyncMock()) as send:
            asyncio.run(navigation.callback_categorie(MagicMock(callback_query=q), MagicMock()))
        send.assert_not_called()
        assert "curling" in q.edit_message_text.call_args.args[0]
