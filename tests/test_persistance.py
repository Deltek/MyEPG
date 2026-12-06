"""Persistance de l'état (#57), compteurs de commandes (#59), /broadcast (#58)."""
import asyncio
from collections import Counter
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.error import Forbidden

import state


@pytest.fixture(autouse=True)
def clean_state():
    state.reset_known_users()
    yield
    state.reset_known_users()


class TestState:
    def test_bind_keeps_existing_and_merges(self):
        state.add_user(1)
        state.track_command("/sport")
        bot_data = {"known_users": {2}, "commands": Counter({"film": 3})}
        state.bind(bot_data)
        assert state.get_known_users() == {1, 2}
        assert bot_data["known_users"] is state.get_known_users()      # écrit dans bot_data
        assert dict(state.get_top_commands()) == {"film": 3, "sport": 1}
        assert "tracking_since" in bot_data

    def test_writes_go_to_bot_data(self):
        bot_data = {}
        state.bind(bot_data)
        state.add_user(7)
        state.track_command("/live")
        assert bot_data["known_users"] == {7} and bot_data["commands"]["live"] == 1

    def test_track_command_parsing(self):
        assert state.track_command("/sport@MyEPGBot gb darts") == "sport"
        assert state.track_command("/Film") == "film"
        assert state.track_command("bonjour") is None
        assert state.track_command("/") is None
        assert state.track_command(None) is None
        assert state.get_top_commands() == [("sport", 1), ("film", 1)]

    def test_remove_user(self):
        state.add_user(5)
        state.remove_user(5)
        state.remove_user(99)          # absent : pas d'erreur
        assert state.get_known_users() == set()

    def test_survives_pickle_roundtrip(self, tmp_path):
        """Ce que PicklePersistence fait entre deux démarrages."""
        import pickle
        bot_data = {}
        state.bind(bot_data)
        state.add_user(42)
        state.track_command("/sport")
        restored = pickle.loads(pickle.dumps(bot_data))
        state.reset_known_users()
        state.bind(restored)
        assert 42 in state.get_known_users() and state.get_top_commands() == [("sport", 1)]


class TestTopCommandsFormat:
    def test_format(self):
        from handlers_admin import format_top_commands
        txt = format_top_commands([("sport", 3), ("live", 1)])
        assert "/sport — *3* \\(75 %\\)" in txt and "/live" in txt
        assert "Aucune" in format_top_commands([])


class TestBroadcast:
    def _bot(self, fail_for=()):
        async def send(chat_id, text):
            if chat_id in fail_for:
                raise Forbidden("bot was blocked by the user")
        return MagicMock(send_message=AsyncMock(side_effect=send))

    def test_send_all_counts_and_removes_blocked(self):
        import broadcast
        for u in (1, 2, 3):
            state.add_user(u)
        bot = self._bot(fail_for={2})
        status = MagicMock(edit_text=AsyncMock())
        with patch.object(broadcast, "SEND_DELAY", 0):
            counts = asyncio.run(broadcast._send_all(bot, [1, 2, 3], "Salut", status))
        assert counts == {"ok": 2, "blocked": 1, "error": 0}
        assert state.get_known_users() == {1, 3}
        assert "✅ 2" in status.edit_text.call_args.args[0]

    def test_command_requires_confirmation(self):
        import broadcast, decorators
        for u in (1, 2, decorators.ADMIN_USER_ID):
            state.add_user(u)
        msg = MagicMock(text="/broadcast Nouvelle version !", reply_text=AsyncMock())
        update = MagicMock(message=msg)
        update.effective_user.id = decorators.ADMIN_USER_ID
        ctx = MagicMock(user_data={})
        asyncio.run(broadcast.broadcast(update, ctx))
        assert ctx.user_data["broadcast_pending"] == "Nouvelle version !"
        kw = msg.reply_text.call_args.kwargs
        assert [b.callback_data for b in kw["reply_markup"].inline_keyboard[0]] == ["broadcast:send", "broadcast:cancel"]
        assert "2 utilisateur" in msg.reply_text.call_args.args[0]      # admin exclu

    def test_cancel(self):
        import broadcast, decorators
        query = MagicMock(data="broadcast:cancel", answer=AsyncMock(), edit_message_text=AsyncMock())
        query.from_user.id = decorators.ADMIN_USER_ID
        ctx = MagicMock(user_data={"broadcast_pending": "x"})
        with patch("broadcast.ADMIN_USER_ID", decorators.ADMIN_USER_ID):
            asyncio.run(broadcast.callback_broadcast(MagicMock(callback_query=query), ctx))
        assert "annulée" in query.edit_message_text.call_args.args[0]
        assert "broadcast_pending" not in ctx.user_data

    def test_callback_refuses_non_admin(self):
        import broadcast
        query = MagicMock(data="broadcast:send", answer=AsyncMock(), edit_message_text=AsyncMock())
        query.from_user.id = 123456
        with patch("broadcast.ADMIN_USER_ID", 1):
            asyncio.run(broadcast.callback_broadcast(MagicMock(callback_query=query), MagicMock(user_data={"broadcast_pending": "x"})))
        query.edit_message_text.assert_not_called()
