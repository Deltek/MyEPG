# ============================================================
# LOGGER — Configuration du logging et gestion des logs
# ============================================================

import logging
import re
from collections import deque
from datetime import datetime
from config import TZ_PARIS

class MemoryLogHandler(logging.Handler):
    def __init__(self, capacity: int = 50):
        super().__init__()
        self.records = deque(maxlen=capacity)

    def emit(self, record: logging.LogRecord):
        if record.levelno >= logging.WARNING:
            self.records.append(record)

_mem_handler = MemoryLogHandler(capacity=50)
_mem_handler.setFormatter(logging.Formatter(
    "%(asctime)s [%(levelname)s] %(name)s — %(message)s", datefmt="%H:%M:%S"
))
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)
logging.getLogger().addHandler(_mem_handler)

# ── Sécurité : ne jamais écrire le token du bot dans les logs ─────────────
# httpx journalise chaque requête en INFO avec l'URL complète
# (https://api.telegram.org/bot<TOKEN>/...) : ces logs finissaient dans
# journalctl et dans les logs publics du workflow Deploy.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

_TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")

def redact_tokens(text: str) -> str:
    """Masque tout token de bot Telegram (<id>:<secret>) dans un texte."""
    return _TOKEN_RE.sub("<token masqué>", text)

class RedactTokenFilter(logging.Filter):
    """Filtre de sécurité : masque les tokens dans tous les messages loggés."""
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if _TOKEN_RE.search(msg):
            record.msg  = redact_tokens(msg)
            record.args = None
        # Les tracebacks aussi (ex. une URL d'API dans le message d'une exception).
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact_tokens(record.exc_text)
        return True

_redact_filter = RedactTokenFilter()
for _handler in logging.getLogger().handlers:
    _handler.addFilter(_redact_filter)

def get_logger():
    return logger

def get_mem_handler():
    return _mem_handler

def format_log_record(record: logging.LogRecord, sanitize_fn) -> str:
    """Formate un enregistrement de log pour affichage."""
    ts = datetime.fromtimestamp(record.created, tz=TZ_PARIS).strftime("%H:%M:%S")
    level = "⚠️" if record.levelno == logging.WARNING else "❌"
    return f"{level} `{ts}` *{sanitize_fn(record.name)}*\n`{sanitize_fn(record.getMessage()[:200])}`"
