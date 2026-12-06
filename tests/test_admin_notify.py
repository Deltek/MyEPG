"""Notifications privées à l'admin (#113)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import admin_notify
from admin_notify import notify_admin

ADMIN = 4242
FAKE  = "1234567890:AAFakeTokenForTestsOnly_xxxxxxxxxxxxx"


@pytest.fixture
def bot():
    admin_notify.reset()
    b = MagicMock(send_message=AsyncMock())
    admin_notify.setup(b)
    with patch.object(admin_notify, "ADMIN_USER_ID", ADMIN):
        yield b
    admin_notify.reset()


def sent(bot):
    return [c.kwargs["text"] for c in bot.send_message.call_args_list]


class TestNotifyAdmin:
    def test_sends_to_admin(self, bot):
        assert asyncio.run(notify_admin("k", "boom"))
        assert bot.send_message.call_args.kwargs == {"chat_id": ADMIN, "text": "boom"}

    def test_throttled_per_key_then_counts(self, bot):
        asyncio.run(notify_admin("k", "1"))
        assert not asyncio.run(notify_admin("k", "2"))
        assert not asyncio.run(notify_admin("k", "3"))
        assert asyncio.run(notify_admin("autre", "x"))          # autre clé : envoyé
        assert len(sent(bot)) == 2
        with patch.object(admin_notify.time, "monotonic",
                          return_value=admin_notify.time.monotonic() + admin_notify.THROTTLE + 1):
            assert asyncio.run(notify_admin("k", "4"))
        assert "+ 2 occurrence(s)" in sent(bot)[-1]

    def test_redacts_token_and_truncates(self, bot):
        asyncio.run(notify_admin("k", f"url bot{FAKE}/x " + "y" * 5000))
        text = sent(bot)[0]
        assert FAKE not in text and "<token masqué>" in text
        assert len(text) <= admin_notify.MAX_LENGTH

    def test_never_raises(self, bot):
        bot.send_message.side_effect = RuntimeError("telegram down")
        assert asyncio.run(notify_admin("k", "x")) is False

    def test_disabled_without_admin_or_bot(self, bot):
        with patch.object(admin_notify, "ADMIN_USER_ID", 0):
            assert asyncio.run(notify_admin("k", "x")) is False
        admin_notify.reset()
        assert asyncio.run(notify_admin("k", "x")) is False
        bot.send_message.assert_not_called()


class TestErrorHandlerNotifies:
    def _run(self, error):
        import error_handler as eh
        ctx = MagicMock(error=error)
        with patch.object(eh, "notify_admin", AsyncMock()) as notify:
            asyncio.run(eh.error_handler(None, ctx))
        return notify

    def test_real_error_notifies(self):
        notify = self._run(ValueError("cassé"))
        key, text = notify.call_args.args
        assert key == "error:ValueError:hors update" and "cassé" in text

    def test_benign_error_does_not_notify(self):
        from telegram.error import TimedOut
        self._run(TimedOut()).assert_not_called()


class TestEpgLoaderNotifies:
    def test_failure_then_recovery(self):
        import epg_loader
        epg_loader.reset_cache()
        with patch.object(epg_loader, "notify_admin", AsyncMock()) as notify, \
             patch.object(epg_loader, "_download", AsyncMock(side_effect=OSError("réseau"))):
            with pytest.raises(OSError):
                asyncio.run(epg_loader.refresh_epg("fr"))
        key, text = notify.call_args.args
        assert key == "epg:fr" and "aucun EPG en cache" in text and "réseau" in text

        import gzip
        xml = gzip.compress(b'<tv><channel id="a"><display-name>A</display-name></channel></tv>')
        with patch.object(epg_loader, "notify_admin", AsyncMock()) as notify, \
             patch.object(epg_loader, "_download", AsyncMock(return_value=xml)):
            asyncio.run(epg_loader.refresh_epg("fr"))
        assert notify.call_args.args[0] == "epg-ok:fr"
        epg_loader.reset_cache()
