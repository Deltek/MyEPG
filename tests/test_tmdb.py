"""Enrichissement TMDB optionnel (#62)."""
import asyncio
import json
from unittest.mock import patch

import httpx
import pytest

import tmdb

PARRAIN = {"title": "Le Parrain", "original_title": "The Godfather", "release_date": "1972-03-14",
           "vote_average": 8.69, "vote_count": 21000, "overview": "Saga de la famille Corleone."}


@pytest.fixture(autouse=True)
def clean():
    tmdb._cache.clear()
    yield
    tmdb._cache.clear()


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


class TestMatching:
    def test_best_match_title_or_original(self):
        info = tmdb.best_match("The Godfather", None, [PARRAIN])
        assert info == {"note": 8.7, "annee": 1972, "synopsis": "Saga de la famille Corleone."}

    def test_rejects_wrong_film_and_year(self):
        assert tmdb.best_match("Le Parrain 3", None, [{"title": "Le Pari", "release_date": "2018-01-01"}]) is None
        assert tmdb.best_match("Le Parrain", 1990, [PARRAIN]) is None

    def test_no_note_with_few_votes(self):
        info = tmdb.best_match("Le Parrain", None, [{**PARRAIN, "vote_count": 3}])
        assert info["note"] is None

    def test_tag(self):
        assert tmdb.tmdb_tag({"tmdb": {"note": 8.7, "annee": 1972}}) == " · ⭐ 8.7 · 1972"
        assert tmdb.tmdb_tag({}) == ""


class TestLookup:
    def test_disabled_without_key(self, monkeypatch):
        monkeypatch.delenv("TMDB_API_KEY", raising=False)
        r = [{"title": "Le Parrain", "desc": ""}]
        asyncio.run(tmdb.enrich(r))
        assert "tmdb" not in r[0]

    def test_v3_key_and_cache(self, monkeypatch):
        monkeypatch.setenv("TMDB_API_KEY", "cle-de-test")
        calls = []
        def handler(req):
            calls.append(dict(req.url.params))
            return httpx.Response(200, content=json.dumps({"results": [PARRAIN]}))
        out = asyncio.run(tmdb.lookup_many(["Le Parrain", "Le Parrain"], client=client(handler)))
        assert out["Le Parrain"]["annee"] == 1972 and len(calls) == 1
        assert calls[0] == {"query": "Le Parrain", "language": "fr-FR", "include_adult": "false",
                            "api_key": "cle-de-test"}
        asyncio.run(tmdb.lookup_many(["Le Parrain"], "fr-FR", client=client(handler)))
        assert len(calls) == 1                              # servi par le cache

    def test_title_with_number_not_split(self, monkeypatch):
        monkeypatch.setenv("TMDB_API_KEY", "k")
        br = {"title": "Blade Runner", "release_date": "1982-06-25", "vote_average": 7.9, "vote_count": 14000}
        out = asyncio.run(tmdb.lookup_many(
            ["Blade Runner 2049"],
            client=client(lambda req: httpx.Response(200, content=json.dumps({"results": [br]})))))
        assert out["Blade Runner 2049"] is None              # pas le film de 1982

    def test_v4_token_header(self, monkeypatch):
        monkeypatch.setenv("TMDB_API_KEY", "eyJfaketoken")
        seen = {}
        def handler(req):
            seen["auth"] = req.headers.get("authorization")
            seen["params"] = dict(req.url.params)
            return httpx.Response(200, content=json.dumps({"results": [PARRAIN]}))
        asyncio.run(tmdb.lookup_many(["Le Parrain"], client=client(handler)))
        assert seen["auth"] == "Bearer eyJfaketoken" and "api_key" not in seen["params"]

    def test_errors_not_cached(self, monkeypatch):
        monkeypatch.setenv("TMDB_API_KEY", "k")
        out = asyncio.run(tmdb.lookup_many(["X"], client=client(lambda req: httpx.Response(500))))
        assert out == {} and tmdb._cache == {}

    def test_enrich_replaces_short_desc_only(self, monkeypatch):
        monkeypatch.setenv("TMDB_API_KEY", "k")
        r = [{"title": "Le Parrain", "desc": "Film."},
             {"title": "Le Parrain", "desc": "x" * 200}]
        async def fake(titles, language, client=None):
            return {"Le Parrain": tmdb.best_match("Le Parrain", None, [PARRAIN])}
        with patch.object(tmdb, "lookup_many", fake):
            asyncio.run(tmdb.enrich(r))
        assert r[0]["desc"] == "Saga de la famille Corleone." and r[1]["desc"] == "x" * 200
        assert r[0]["tmdb"]["note"] == 8.7

    def test_budget(self, monkeypatch):
        monkeypatch.setenv("TMDB_API_KEY", "k")
        monkeypatch.setattr(tmdb, "BUDGET", 0.2)
        async def slow(req):
            await asyncio.sleep(2)
            return httpx.Response(200, content=b'{"results": []}')
        out = asyncio.run(tmdb.lookup_many(["A", "B"], client=client(slow)))
        assert out == {}
