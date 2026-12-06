"""/testepg : sonde async des sources EPG (#108)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import handlers_admin
from handlers_admin import probe_epg_url

_RealClient = httpx.AsyncClient


def with_transport(handler):
    """Remplace httpx.AsyncClient par un client sur transport simulé."""
    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return _RealClient(*args, **kwargs)
    return patch("httpx.AsyncClient", side_effect=factory)


class TestProbe:
    def test_ok_reads_first_chunk_only(self):
        with with_transport(lambda req: httpx.Response(200, content=b"x" * 10000)):
            ok, detail = asyncio.run(probe_epg_url("https://epg.test/fr.xml.gz"))
        assert ok and "📥" in detail and "B" in detail

    def test_http_error(self):
        with with_transport(lambda req: httpx.Response(404)):
            ok, detail = asyncio.run(probe_epg_url("https://epg.test/fr.xml.gz"))
        assert not ok and detail.startswith("HTTPStatusError")

    def test_timeout(self):
        def boom(req):
            raise httpx.ReadTimeout("lent", request=req)
        with with_transport(boom):
            ok, detail = asyncio.run(probe_epg_url("https://epg.test/fr.xml.gz", timeout=3))
        assert not ok and detail == "Timeout (>3s)"

    def test_does_not_block_event_loop(self):
        """Une sonde lente laisse tourner les autres tâches (l'ancien requests.get les bloquait)."""
        async def slow(req):
            await asyncio.sleep(0.2)
            return httpx.Response(200, content=b"ok")

        async def run():
            ticks = 0
            async def ticker():
                nonlocal ticks
                while True:
                    await asyncio.sleep(0.01)
                    ticks += 1
            t = asyncio.create_task(ticker())
            with with_transport(slow):
                await probe_epg_url("https://epg.test/fr.xml.gz")
            t.cancel()
            return ticks
        assert asyncio.run(run()) >= 5


class TestCommand:
    def test_escapes_details(self):
        msg = MagicMock(edit_text=AsyncMock())
        update = MagicMock()
        update.message.reply_text = AsyncMock(return_value=msg)
        import decorators
        update.effective_user.id = decorators.ADMIN_USER_ID
        with patch.object(handlers_admin, "probe_epg_url",
                          AsyncMock(return_value=(False, "ConnectError: [Errno -2] nom.inconnu"))):
            asyncio.run(handlers_admin.testepg(update, MagicMock(args=["fr"])))
        text = msg.edit_text.call_args.args[0]
        assert "\\[Errno \\-2\\] nom\\.inconnu" in text
