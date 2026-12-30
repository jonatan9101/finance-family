"""Deterministic substantive message policy (RF-08) for selective household memory indexing."""

import re
from typing import Optional
import unicodedata


_PURE_COURTESY_PHRASES = frozenset({
    "hola",
    "hola a todos",
    "hola familia",
    "hola buenos dias",
    "hola buenas tardes",
    "hola buenas noches",
    "buenos dias",
    "buenos dias a todos",
    "buenos dias familia",
    "buen dia",
    "buen dia a todos",
    "buenas tardes",
    "buenas tardes a todos",
    "buenas tardes familia",
    "buenas noches",
    "buenas noches a todos",
    "buenas noches familia",
    "feliz dia",
    "feliz dia a todos",
    "feliz tarde",
    "feliz noche",
    "que descansen",
    "que descanse",
    "descansen",
    "gracias",
    "muchas gracias",
    "muchas gracias a todos",
    "muchas gracias por todo",
    "mil gracias",
    "gracias por todo",
    "de nada",
    "con gusto",
    "con mucho gusto",
    "un abrazo",
    "un abrazo a todos",
    "igualmente",
    "ok",
    "okay",
    "okey",
    "dale",
    "listo",
    "perfecto",
    "super",
    "genial",
    "excelente",
    "bien",
    "todo bien",
    "si",
    "no",
    "claro",
    "entendido",
    "enterado",
    "jaja",
    "jajaja",
    "jajajaja",
    "jeje",
    "chao",
    "adios",
    "hasta manana",
    "hasta luego",
    "amen",
    "bendiciones",
    "saludos",
    "saludos a todos",
})

_OMITTED_PLACEHOLDERS = frozenset({
    "image omitted",
    "media omitted",
    "video omitted",
    "audio omitted",
    "sticker omitted",
    "document omitted",
    "multimedia omitido",
    "imagen omitida",
    "audio omitido",
    "video omitido",
    "sticker omitido",
    "null",
})


def _normalize_for_policy(text: str) -> str:
    """Strips accents (NFD), emojis, and loose punctuation, keeping lowercase letters, digits and single spaces."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    no_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    alnum_spaces = re.sub(r"[^a-z0-9\s]", " ", no_marks)
    return re.sub(r"\s+", " ", alnum_spaces).strip()


def is_substantive_message(text: Optional[str]) -> bool:
    """Returns True iff a text message carries meaningful household context eligible for memory indexing (RF-08).

    Discards trivial greetings, normalized pure courtesy phrases (even if >= 15 chars / >= 3 words),
    standalone emojis, omitted-media placeholders, and single-word chatter.
    """
    if not text or not isinstance(text, str):
        return False

    normalized = _normalize_for_policy(text)
    if not normalized:
        return False

    if normalized in _OMITTED_PLACEHOLDERS:
        return False

    if normalized in _PURE_COURTESY_PHRASES:
        return False

    words = [w for w in normalized.split(" ") if w]
    alnum_chars = "".join(words)
    meaningful_words = [w for w in words if len(w) >= 2]

    # Condition 1: At least 15 alphanumeric characters
    if len(alnum_chars) >= 15:
        return True

    # Condition 2: At least 3 meaningful words (len >= 2)
    if len(meaningful_words) >= 3:
        return True

    # Condition 3: Numeric figure combined with contextual text (>= 2 words)
    if re.search(r"\d", normalized) and len(words) >= 2:
        return True

    return False
