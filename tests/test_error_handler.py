import asyncio
import logging
from unittest.mock import MagicMock

import pytest
from telegram.error import BadRequest, NetworkError, TimedOut

from error_handler import classify_error, error_handler


class TestClassifyError:
    @pytest.mark.parametrize("err", [
        NetworkError("Bad Gateway"),
        NetworkError("httpx.ReadError: "),
        TimedOut(),
        BadRequest("Query is too old and response timeout expired or query id is invalid"),
        BadRequest("Message is not modified: specified new message content ..."),
    ])
    def test_benign(self, err):
        assert classify_error(err) == "benign"

    @pytest.mark.parametrize("err", [
        BadRequest("Can't parse entities: character '-' is reserved"),
        ValueError("boom"),
        KeyError("x"),
    ])
    def test_real_errors(self, err):
        assert classify_error(err) == "error"


class TestErrorHandler:
    def _run(self, err, caplog):
        ctx = MagicMock(error=err)
        with caplog.at_level(logging.INFO, logger="logger_utils"):
            asyncio.run(error_handler(None, ctx))
        return [r for r in caplog.records if r.name == "logger_utils"]

    def test_benign_is_one_warning_line(self, caplog):
        recs = self._run(NetworkError("Bad Gateway"), caplog)
        assert len(recs) == 1 and recs[0].levelno == logging.WARNING
        assert recs[0].exc_info is None

    def test_real_error_logged_with_traceback(self, caplog):
        try:
            raise ValueError("boom")
        except ValueError as e:
            err = e
        recs = self._run(err, caplog)
        assert len(recs) == 1 and recs[0].levelno == logging.ERROR
        assert recs[0].exc_info is not None
