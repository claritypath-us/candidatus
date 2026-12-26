"""Text cleanup shared by saving and searching, so both sides always agree."""

import re
import unicodedata

from candidatus.enums import ContactKind

_AMPERSAND = re.compile(r"\b(\w)\s?&\s?(\w)\b")
_MIN_PHONE_DIGITS = 7


def fold(text: str) -> str:
    """Remove accents and keep terms such as M&A as one searchable word.

    Args:
        text: Any text.

    Returns:
        Text for the search index or a search query.
    """
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return _AMPERSAND.sub(r"\1and\2", plain)


def normalize(text: str) -> str:
    """Reduce a name to a form for comparing: no accents, case or extra spaces.

    Args:
        text: A name or label.

    Returns:
        The comparable form.
    """
    return " ".join(fold(text).casefold().split())


def normalize_contact(kind: ContactKind, value: str) -> str:
    """Reduce contact details to a form for comparing.

    Args:
        kind: What the value is.
        value: The value as typed.

    Returns:
        Digits for a phone, a bare address for links, lower case for the rest.
    """
    if kind is ContactKind.PHONE:
        digits = re.sub(r"\D", "", value)
        return digits if len(digits) >= _MIN_PHONE_DIGITS else normalize(value)
    if kind in {ContactKind.LINKEDIN, ContactKind.WEBSITE}:
        bare = re.sub(r"^https?://(www\.)?", "", value.strip().casefold())
        return bare.split("?")[0].rstrip("/")
    return normalize(value)
