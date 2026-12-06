import logging

from logger_utils import redact_tokens, RedactTokenFilter

FAKE = "1234567890:AAFakeTokenForTestsOnly_xxxxxxxxxxxxx"


class TestTokenRedaction:
    def test_httpx_info_logs_disabled(self):
        assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
        assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING

    def test_redact_tokens_in_url(self):
        url = f"POST https://api.telegram.org/bot{FAKE}/getUpdates"
        out = redact_tokens(url)
        assert FAKE not in out and "getUpdates" in out

    def test_no_false_positive_on_times(self):
        assert redact_tokens("20240101120000 +0100 12:30") == "20240101120000 +0100 12:30"

    def test_filter_redacts_message_and_args(self):
        rec = logging.LogRecord("x", logging.INFO, __file__, 1, "Requête %s", (f"bot{FAKE}/x",), None)
        RedactTokenFilter().filter(rec)
        assert FAKE not in rec.getMessage()

    def test_filter_redacts_traceback(self):
        try:
            raise RuntimeError(f"https://api.telegram.org/bot{FAKE}/send")
        except RuntimeError:
            import sys
            rec = logging.LogRecord("x", logging.ERROR, __file__, 1, "boom", None, sys.exc_info())
        RedactTokenFilter().filter(rec)
        assert FAKE not in logging.Formatter().format(rec)

    def test_root_handlers_have_filter(self):
        assert all(
            any(isinstance(f, RedactTokenFilter) for f in h.filters)
            for h in logging.getLogger().handlers
            if not h.__class__.__module__.startswith("_pytest")
        )
