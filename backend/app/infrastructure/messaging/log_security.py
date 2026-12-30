import logging
import re
import traceback


_TELEGRAM_BOT_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")
_BEARER_TOKEN_RE = re.compile(r"(Bearer\s+)\S+", re.IGNORECASE)
_GOOGLE_API_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")
_OPENAI_API_KEY_RE = re.compile(r"\bsk-(?:proj-)?[0-9A-Za-z_-]{16,}\b")
_JWT_TOKEN_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_URI_PASSWORD_RE = re.compile(r"((?:postgres(?:ql)?|https?)://[^:\s/@]+:)([^@\s/]+)(@)", re.IGNORECASE)
_APIKEY_HEADER_RE = re.compile(r"""((?:apikey|api_key|service_role_key)["']?\s*[:=]\s*["']?)[^\s"',}]+""", re.IGNORECASE)


def redact_secrets(text: str) -> str:
    """Redacts Telegram bot tokens, Bearer/JWT tokens, LLM API keys, apikey headers, and DB passwords."""
    if not text:
        return text
    cleaned = _TELEGRAM_BOT_TOKEN_RE.sub("bot***REDACTED***", text)
    cleaned = _BEARER_TOKEN_RE.sub(r"\1***REDACTED***", cleaned)
    cleaned = _GOOGLE_API_KEY_RE.sub("AIza***REDACTED***", cleaned)
    cleaned = _OPENAI_API_KEY_RE.sub("sk-***REDACTED***", cleaned)
    cleaned = _JWT_TOKEN_RE.sub("***JWT_REDACTED***", cleaned)
    cleaned = _URI_PASSWORD_RE.sub(r"\1***REDACTED***\3", cleaned)
    cleaned = _APIKEY_HEADER_RE.sub(r"\1***REDACTED***", cleaned)
    return cleaned


class SecretRedactingLogFilter(logging.Filter):
    """Global logging filter preventing secrets, tokens, API keys, and DB passwords from appearing in logs or tracebacks."""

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

        if record.exc_info:
            try:
                formatted_exc = "".join(traceback.format_exception(*record.exc_info)).rstrip("\n")
                record.exc_text = redact_secrets(formatted_exc)
                record.exc_info = None
            except Exception:
                record.exc_text = redact_secrets(str(record.exc_text or ""))
                record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact_secrets(record.exc_text)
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
