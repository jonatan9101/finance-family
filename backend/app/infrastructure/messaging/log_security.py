import logging
import re
from typing import Any


_TELEGRAM_BOT_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")
_BEARER_TOKEN_RE = re.compile(r"(Bearer\s+)\S+", re.IGNORECASE)


def redact_secrets(text: str) -> str:
    """Redacts Telegram bot tokens and Bearer JWT tokens from log strings."""
    if not text:
        return text
    cleaned = _TELEGRAM_BOT_TOKEN_RE.sub("bot***REDACTED***", text)
    cleaned = _BEARER_TOKEN_RE.sub(r"\1***REDACTED***", cleaned)
    return cleaned


class SecretRedactingLogFilter(logging.Filter):
    """Global logging filter preventing Telegram bot tokens and Bearer tokens from appearing in logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_secrets(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
            elif isinstance(record.msg, str):
                record.msg = redact_secrets(record.msg)
        except Exception:
            if isinstance(record.msg, str):
                record.msg = redact_secrets(record.msg)
            record.args = ()
        return True


def configure_messaging_log_security() -> None:
    """Silences httpx/httpcore INFO URL logs and installs SecretRedactingLogFilter globally."""
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    root_logger = logging.getLogger()
    if not any(isinstance(f, SecretRedactingLogFilter) for f in root_logger.filters):
        root_logger.addFilter(SecretRedactingLogFilter())

    for handler in root_logger.handlers:
        if not any(isinstance(f, SecretRedactingLogFilter) for f in handler.filters):
            handler.addFilter(SecretRedactingLogFilter())
