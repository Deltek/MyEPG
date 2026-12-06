"""Option « 📅 Les 7 prochains jours » de /sport (callback_data sport_<pays>:w[:…])."""
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from builders import build_sport_week
from keyboards import day_keyboard, WEEK
from senders import _week_lines, send_week_blocs

NOW = datetime(2024, 1, 1, 17, 0, tzinfo=timezone.utc)


def prog(h, title="Darts", channel="Sky Sports Arena", live=False, day=0):
    start = NOW + timedelta(days=day, hours=h)
    return {"start": start, "stop": start + timedelta(hours=1), "title": title,
            "channel": channel, "ch_id": channel, "duree": "1h", "live": live, "new": False}


def callbacks_of(kb):
    return [b.callback_data for row in kb.inline_keyboard for b in row]


class TestKeyboard:
    def test_week_button_only_when_asked(self):
        assert len(callbacks_of(day_keyboard("sport_gb", ":darts"))) == 7
        cbs = callbacks_of(day_keyboard("sport_gb", ":darts:d", week=True))
        assert cbs[-1] == f"sport_gb:{WEEK}:darts:d" and len(cbs) == 8

    def test_week_callback_fits(self):
        assert len(f"sport_gb:{WEEK}:{'x' * 40}:d".encode()) <= 64


class TestBuildSportWeek:
    def test_keeps_only_non_empty_days(self):
        def fake(root, day_offset, ch_list, **kw):
            res = [{"x": day_offset}] if day_offset in (0, 3) else []
            return res, f"Jour {day_offset}", NOW
        with patch("builders.build_sport_results", side_effect=fake) as b:
            days, now = build_sport_week(None, [], country="gb", discipline="darts", only_live=True)
        assert [label for label, _ in days] == ["Jour 0", "Jour 3"]
        assert b.call_count == 7 and now == NOW
        assert b.call_args.kwargs == {"country": "gb", "discipline": "darts", "only_live": True}


class TestWeekLines:
    def test_merges_same_programme_on_several_channels(self):
        days = [("Lundi", [prog(1, channel="Sky Sports Arena", live=True),
                           prog(1, channel="Sky Sports Main Event", live=True),
                           prog(3, title="Snooker")])]
        lines = _week_lines(days, NOW)
        assert sum(n for _, n in lines) == 2
        darts = lines[1][0]
        assert "Sky Sports Arena, Sky Sports Main Event" in darts and "📡 Direct" in darts

    def test_chronological_with_day_headers(self):
        days = [("Lundi", [prog(5, "B"), prog(1, "A")]), ("Mardi", [prog(2, "C", day=1)])]
        texts = [t for t, _ in _week_lines(days, NOW)]
        assert "Lundi" in texts[0] and "A" in texts[1] and "B" in texts[2]
        assert "Mardi" in texts[3]


class TestSendWeekBlocs:
    def _send(self, days, **kw):
        edit, send = AsyncMock(), AsyncMock()
        asyncio.run(send_week_blocs(days, NOW, "⚽ *Sport*", edit, send, **kw))
        return edit, send

    def test_single_message(self):
        edit, send = self._send([("Lundi", [prog(1), prog(3, "Snooker")])])
        assert "2 programme" in edit.call_args.args[0]
        send.assert_not_called()

    def test_truncates_beyond_max_messages(self):
        progs = [prog(h / 10, f"Match {h} " + "x" * 80) for h in range(200)]
        edit, send = self._send([("Lundi", progs)], max_messages=2)
        assert send.call_count == 1
        assert "de plus" in send.call_args.args[0]


class TestCallbackWeek:
    def _run(self, data, days):
        import callbacks
        query = MagicMock(data=data, answer=AsyncMock(), edit_message_text=AsyncMock())
        with patch.object(callbacks, "load_epg", AsyncMock(return_value=None)), \
             patch.object(callbacks, "build_sport_week", return_value=(days, NOW)) as week, \
             patch.object(callbacks, "build_sport_results") as day, \
             patch.object(callbacks, "send_week_blocs", AsyncMock()) as send:
            asyncio.run(callbacks.callback_sport(MagicMock(callback_query=query), MagicMock()))
        return week, day, send, query

    def test_week_with_discipline_and_direct(self):
        week, day, send, _ = self._run("sport_gb:w:darts:d", [("Lundi", [prog(1)])])
        day.assert_not_called()
        assert week.call_args.kwargs == {"country": "gb", "discipline": "darts", "only_live": True}
        assert "7 prochains jours" in send.call_args.kwargs["header"]

    def test_week_no_result(self):
        _, _, send, query = self._run("sport_fr:w::d", [])
        send.assert_not_called()
        assert "7 prochains jours" in query.edit_message_text.call_args.args[0]


class TestSportCommandWeek:
    def _cbs(self, args):
        import handlers_public
        msg = MagicMock(reply_text=AsyncMock())
        asyncio.run(handlers_public.sport(MagicMock(message=msg), MagicMock(args=args)))
        return callbacks_of(msg.reply_text.call_args.kwargs["reply_markup"])

    def test_week_button_with_filter(self):
        assert self._cbs(["gb", "darts"])[-1] == "sport_gb:w:darts"
        assert self._cbs(["direct"])[-1] == "sport_fr:w::d"

    def test_no_week_button_without_filter(self):
        assert WEEK not in " ".join(self._cbs(["gb"]))
