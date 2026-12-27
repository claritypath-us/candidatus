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


_SHORT_FORMS = {
    "ceo": "chief executive officer",
    "cfo": "chief financial officer",
    "coo": "chief operating officer",
    "cto": "chief technology officer",
    "cio": "chief information officer",
    "cmo": "chief marketing officer",
    "chro": "chief human resources officer",
    "cro": "chief revenue officer",
    "ciso": "chief information security officer",
    "vp": "vice president",
    "svp": "senior vice president",
    "evp": "executive vice president",
    "avp": "assistant vice president",
    "gm": "general manager",
    "ipo": "initial public offering",
}
_LONG_FORMS = {long: short for short, long in _SHORT_FORMS.items()}
_STATES = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california",
    "co": "colorado", "ct": "connecticut", "de": "delaware", "dc": "district of columbia",
    "fl": "florida", "ga": "georgia", "hi": "hawaii", "id": "idaho", "il": "illinois",
    "in": "indiana", "ia": "iowa", "ks": "kansas", "ky": "kentucky", "la": "louisiana",
    "me": "maine", "md": "maryland", "ma": "massachusetts", "mi": "michigan", "mn": "minnesota",
    "ms": "mississippi", "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada",
    "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico", "ny": "new york",
    "nc": "north carolina", "nd": "north dakota", "oh": "ohio", "ok": "oklahoma", "or": "oregon",
    "pa": "pennsylvania", "ri": "rhode island", "sc": "south carolina", "sd": "south dakota",
    "tn": "tennessee", "tx": "texas", "ut": "utah", "vt": "vermont", "va": "virginia",
    "wa": "washington", "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming",
}  # fmt: skip
_STATE_CODES = {name: code for code, name in _STATES.items()}
_LEGAL = {
    "inc", "incorporated", "llc", "llp", "lp", "ltd", "limited", "corp", "corporation", "co",
    "company", "plc", "gmbh", "ag", "sa", "nv", "bv", "pllc", "pc",
}  # fmt: skip


def variants(words: str) -> list[str]:
    """Give a title and its short or long form, such as CFO and Chief Financial Officer.

    Args:
        words: A word or phrase.

    Returns:
        The words, then the other form if there is one.
    """
    plain = normalize(words)
    other = _SHORT_FORMS.get(plain) or _LONG_FORMS.get(plain)
    return [words, other] if other else [words]


def state_forms(place: str) -> tuple[str, str] | None:
    """Recognise a US state by its code or its name.

    Args:
        place: A place as typed.

    Returns:
        The code and the name, or None if it is not a state.
    """
    plain = normalize(place)
    if plain in _STATES:
        return plain, _STATES[plain]
    if plain in _STATE_CODES:
        return _STATE_CODES[plain], plain
    return None


def organization_key(name: str) -> str:
    """Reduce a company or school name to a form that its spellings share.

    Args:
        name: Such as ``The Acme Company, Inc.``

    Returns:
        Such as ``acme``: no punctuation, "the", or legal form.
    """
    words = re.sub(
        r"[^\w\s&]", " ", re.sub(r"(?<=\w)[.'\u2019](?=\w)", "", normalize(name))
    ).split()
    words = ["university" if word == "univ" else word for word in words]
    kept = words[1:] if words[:1] == ["the"] else words
    while len(kept) > 1 and kept[-1] in _LEGAL:
        kept = kept[:-1]
    return " ".join(kept or words)
