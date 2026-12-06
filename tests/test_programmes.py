"""Helpers communs issus du refactor : programmes, normalisation, erreurs."""
import asyncio
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from programmes import prog_times, in_window, to_result
from utils import normalize_text, compact_text, strip_accents, country_of

P = ('<programme start="20261206200000 +0000" stop="20261206213000 +0000" channel="TF1.fr">'
     '<title>Le Film</title><desc>Un film.</desc><category>Film</category>'
     '<episode-num>S1 E2</episode-num><new/><live/></programme>')
T0 = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 12, 6, 21, 0, tzinfo=timezone.utc)


def prog(xml=P):
    return ET.fromstring(xml)


class TestProgrammes:
    def test_prog_times(self):
        start, stop = prog_times(prog())
        assert (start.hour, stop.hour, stop.minute) == (20, 21, 30)
        assert prog_times(ET.fromstring('<programme start="nope" stop=""/>')) is None
        assert prog_times(ET.fromstring('<programme/>')) is None

    def test_in_window_bounds(self):
        assert len(list(in_window([prog()], T0, T1))) == 1
        assert list(in_window([prog()], T1, T1.replace(hour=23))) == []
        start = datetime(2026, 12, 6, 20, 0, tzinfo=timezone.utc)
        assert len(list(in_window([prog()], start, T1))) == 1        # début inclus
        assert list(in_window([prog()], T0, start)) == []            # fin exclue

    def test_to_result_fields(self):
        p = prog()
        r = to_result(p, *prog_times(p), {"TF1.fr": "FR - TF1"}, placeholder=False)
        assert r["title"] == "Le Film" and r["channel"] == "TF1" and r["ch_id"] == "TF1.fr"
        assert r["new"] and r["live"] and r["episode"] == "S1E2" and r["cats"] == "Film"
        assert r["duree"] and r["placeholder"] is False

    def test_to_result_uses_given_title_desc(self):
        p = prog()
        r = to_result(p, *prog_times(p), {}, title="Autre", desc="")
        assert r["title"] == "Autre" and r["desc"] == "" and r["channel"] == "TF1.fr"


class TestNormalisation:
    def test_forms(self):
        assert strip_accents("Équipe") == "Equipe"
        assert normalize_text("  Équipe   de FRANCE ") == "equipe de france"
        assert compact_text("Équipe de France !") == "equipedefrance"
        assert normalize_text(None) == "" and compact_text(None) == ""

    def test_country_of(self):
        assert country_of("BBCOne.uk") == "gb" and country_of("TF1.fr") == "fr"


class TestReportFailure:
    def test_logs_and_replies(self):
        from error_handler import report_failure, ERREUR_GENERIQUE
        reply = AsyncMock()
        with patch("error_handler.logger") as log:
            try:
                raise ValueError("boom")
            except ValueError:
                asyncio.run(report_failure(reply, "Erreur /test"))
        log.exception.assert_called_once_with("Erreur /test")
        reply.assert_awaited_once_with(ERREUR_GENERIQUE)

    def test_reply_failure_is_swallowed(self):
        from error_handler import report_failure
        reply = AsyncMock(side_effect=RuntimeError("message supprimé"))
        with patch("error_handler.logger") as log:
            asyncio.run(report_failure(reply, "x"))
        log.warning.assert_called_once()
