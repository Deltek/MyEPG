import xml.etree.ElementTree as ET

import epg_loader
from epg_loader import (
    get_epg_channels, get_epg_index, get_cache, get_cache_prev, reset_cache,
)


class TestEpgLoaderCache:
    def setup_method(self):
        reset_cache()  # isolation : repart d'un cache vide

    def teardown_method(self):
        reset_cache()  # ne pas polluer les tests fallback (epg_query, builders)

    def test_fresh_cache_getters_empty(self):
        assert get_epg_channels("fr") == {}
        assert get_epg_index("fr") == {}

    def test_get_epg_channels_returns_cached(self):
        epg_loader._cache["fr"]["channels"] = {"TF1.fr": "FR - TF1"}
        assert get_epg_channels("fr") == {"TF1.fr": "FR - TF1"}

    def test_get_epg_index_returns_cached(self):
        prog = ET.Element("programme", {"channel": "TF1.fr"})
        epg_loader._cache["fr"]["index"] = {"TF1.fr": [prog]}
        idx = get_epg_index("fr")
        assert "TF1.fr" in idx and idx["TF1.fr"] == [prog]

    def test_reset_clears_channels_and_index(self):
        epg_loader._cache["fr"]["channels"] = {"TF1.fr": "FR - TF1"}
        epg_loader._cache["fr"]["index"] = {"TF1.fr": []}
        reset_cache()
        assert get_epg_channels("fr") == {}
        assert get_epg_index("fr") == {}

    def test_get_cache_all_vs_country(self):
        full = get_cache()              # tout le cache
        assert "fr" in full and "gb" in full
        entry = get_cache("fr")         # une seule entrée
        assert "tree" in entry and "index" in entry

    def test_get_cache_prev_structure(self):
        prev = get_cache_prev("fr")
        assert "titles" in prev
        assert isinstance(prev["titles"], set)


# ──────────────────────────────────────────
# Chargement non bloquant, verrou, cache périmé servi, /refresh sûr
# ──────────────────────────────────────────
import asyncio
import gzip
import time

import pytest

from config import CACHE_TTL
from epg_loader import load_epg, refresh_epg, _parse_and_index


def _epg_gz(title: str = "Journal") -> bytes:
    xml = (
        '<tv><channel id="TF1.fr"><display-name>FR - TF1</display-name></channel>'
        f'<programme start="20240101200000 +0100" stop="20240101210000 +0100" channel="TF1.fr">'
        f'<title>{title}</title></programme>'
        '<programme start="bad" stop="20240101220000 +0100" channel="TF1.fr">'
        '<title>Film 2021</title></programme></tv>'
    )
    return gzip.compress(xml.encode())


class FakeSource:
    """Remplace epg_loader._download : compte les appels, peut échouer."""
    def __init__(self, delay: float = 0.05):
        self.calls, self.fail, self.delay, self.title = 0, False, delay, "Journal"

    async def __call__(self, country):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.fail:
            raise ConnectionError("réseau HS")
        return _epg_gz(self.title)


@pytest.fixture
def source(monkeypatch):
    reset_cache()
    src = FakeSource()
    monkeypatch.setattr(epg_loader, "_download", src)
    yield src
    reset_cache()


def _expire(country="fr"):
    epg_loader._cache[country]["loaded_at"] = time.time() - CACHE_TTL - 1


class TestParseAndIndex:
    def test_builds_channels_index_and_counters(self):
        entry = _parse_and_index(_epg_gz())
        assert entry["channels"] == {"TF1.fr": "FR - TF1"}
        assert len(entry["index"]["TF1.fr"]) == 2      # horodatage invalide gardé dans l'index
        assert entry["nb_prog"] == 2
        assert entry["size"] > 0
        assert entry["titles"] == {"Journal", "Film 2021"}


class TestLoadEpgAsync:
    def test_concurrent_requests_download_once(self, source):
        async def run():
            return await asyncio.gather(*[load_epg("fr") for _ in range(5)])
        roots = asyncio.run(run())
        assert source.calls == 1
        assert all(r is roots[0] for r in roots)

    def test_event_loop_not_blocked_while_parsing(self, source, monkeypatch):
        def slow_parse(content):
            time.sleep(0.3)                             # parsing lourd simulé
            return _parse_and_index(content)
        monkeypatch.setattr(epg_loader, "_parse_and_index", slow_parse)

        async def run():
            ticks = 0
            async def ticker():
                nonlocal ticks
                while True:
                    await asyncio.sleep(0.01)
                    ticks += 1
            t = asyncio.create_task(ticker())
            await load_epg("fr")
            t.cancel()
            return ticks
        assert asyncio.run(run()) >= 10                 # la boucle a continué à tourner

    def test_expired_cache_served_then_refreshed_in_background(self, source):
        async def run():
            old = await load_epg("fr")
            _expire()
            source.title = "Nouveau"
            served = await load_epg("fr")               # retour immédiat, pas d'attente
            assert served is old
            await epg_loader._bg_tasks["fr"]
            return old
        old = asyncio.run(run())
        assert source.calls == 2
        assert get_cache("fr")["tree"] is not old
        assert get_cache_prev("fr")["titles"] == {"Journal", "Film 2021"}
        assert "Nouveau" in get_cache("fr")["titles"]

    def test_refresh_failure_keeps_cache(self, source):
        async def run():
            root = await load_epg("fr")
            source.fail = True
            with pytest.raises(ConnectionError):
                await refresh_epg("fr")
            return root
        root = asyncio.run(run())
        assert get_cache("fr")["tree"] is root

    def test_no_background_retry_right_after_failure(self, source):
        async def run():
            await load_epg("fr")
            source.fail = True
            with pytest.raises(ConnectionError):
                await refresh_epg("fr")
            _expire()
            for _ in range(10):
                await load_epg("fr")
            await asyncio.sleep(0.1)
        asyncio.run(run())
        assert source.calls == 2                        # chargement initial + refresh raté

    def test_first_load_failure_raises(self, source):
        source.fail = True
        with pytest.raises(ConnectionError):
            asyncio.run(load_epg("fr"))
        assert get_cache("fr")["tree"] is None


class TestPreload:
    def test_preload_only_fr(self, source):
        """GB n'est pas préchargé : FR + GB dépassent la RAM du serveur de prod."""
        asyncio.run(epg_loader.preload_all())
        assert get_cache("fr")["tree"] is not None
        assert get_cache("gb")["tree"] is None

    def test_start_preload_runs_in_background(self, source):
        async def run():
            task = epg_loader.start_preload()
            assert not task.done()
            await task
        asyncio.run(run())
        assert get_cache("fr")["tree"] is not None


class TestSlimTree:
    """L'arbre gardé en mémoire ne contient que ce que le bot lit."""
    XML = (
        '<tv><channel id="BBC1.uk"><display-name lang="en">BBC One</display-name>'
        '<display-name>BBC1</display-name><icon src="https://x/logo.png"/></channel>'
        '<programme start="20240101200000 +0000" stop="20240101210000 +0000" channel="BBC1.uk">'
        '<title lang="en">EastEnders</title><desc lang="en">Drama in Walford.</desc>'
        '<category lang="en">Soap</category><category lang="en">Drama</category>'
        '<credits><actor>A</actor><producer>P</producer></credits><date>2024</date>'
        '<icon src="https://x/img.jpg"/><episode-num system="onscreen">S1E2</episode-num>'
        '<new/><live/><previously-shown/></programme></tv>'
    )

    def _entry(self):
        return _parse_and_index(gzip.compress(self.XML.encode()))

    def test_keeps_what_the_bot_reads(self):
        e = self._entry()
        prog = e["index"]["BBC1.uk"][0]
        assert prog.get("start") == "20240101200000 +0000" and prog.get("channel") == "BBC1.uk"
        assert prog.findtext("title") == "EastEnders"
        assert prog.findtext("desc") == "Drama in Walford."
        assert [c.text for c in prog.findall("category")] == ["Soap", "Drama"]
        for marker in ("new", "live", "episode-num", "icon"):  # présence seulement
            assert prog.find(marker) is not None
        assert e["channels"] == {"BBC1.uk": "BBC One"}         # premier display-name

    def test_drops_unused_data(self):
        e = self._entry()
        prog = e["index"]["BBC1.uk"][0]
        assert {c.tag for c in prog} == {"title", "desc", "category", "new", "live", "episode-num", "icon"}
        assert all(not c.attrib for c in prog)                  # attributs lang/src/system retirés
        ch = e["tree"].find("channel")
        assert [c.tag for c in ch] == ["display-name"]

    def test_shares_repeated_strings(self):
        xml = "<tv>" + "".join(
            f'<programme start="20240101200000 +0000" stop="20240101210000 +0000" channel="TF1.fr">'
            f'<title>T{i}</title><category>Film</category></programme>' for i in range(3)
        ) + "</tv>"
        progs = _parse_and_index(gzip.compress(xml.encode()))["index"]["TF1.fr"]
        assert progs[0].get("start") is progs[2].get("start")
        assert progs[0].find("category").text is progs[2].find("category").text

    def test_size_is_uncompressed_xml_size(self):
        assert self._entry()["size"] == len(self.XML.encode())

    def test_empty_or_invalid_epg_raises(self):
        with pytest.raises(ET.ParseError):
            _parse_and_index(gzip.compress(b"<tv>"))
