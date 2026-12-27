"""Search words: AND, OR, NOT, brackets, "phrases", prefixes* and common abbreviations."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import reduce
from itertools import groupby
from typing import Any

from sqlalchemy import ColumnElement, cast, func
from sqlalchemy.dialects.postgresql import REGCONFIG

from candidatus.config import get_settings
from candidatus.errors import AppError
from candidatus.text import fold, normalize, variants

_TOKEN = re.compile(r'"([^"]*)"?|([()])|((?:[^\s()"])+)')
_SMART_QUOTES = str.maketrans("“”„«»", '"""""')
_MAX_WORDS = 60
_MIN_STEM = 4
_ENDINGS = re.compile(r"(?:ations?|ments?|ings?|ers?|ors?|ies|ed|es|e|s|y)$")


@dataclass(frozen=True)
class Leaf:
    """A word or phrase to look for."""

    text: str
    phrase: bool = False
    prefix: bool = False


@dataclass(frozen=True)
class Group:
    """Parts joined by ``and``, ``or`` or ``not``. ``not`` has one part."""

    how: str
    parts: tuple["Node", ...]


Node = Leaf | Group


class _Parser:
    """Reads a query from left to right. NOT binds first, then AND, then OR."""

    def __init__(self, text: str) -> None:
        """Split a query into words, phrases, brackets and operators."""
        self.tokens: list[tuple[str, str]] = []
        for match in _TOKEN.finditer(text.translate(_SMART_QUOTES)):
            phrase, bracket, word = match.groups()
            if phrase is not None:
                if phrase.strip():
                    self.tokens.append(("phrase", phrase))
            elif bracket:
                self.tokens.append((bracket, bracket))
            elif word in {"AND", "OR", "NOT"}:
                self.tokens.append((word, word))
            elif word.startswith("-") and len(word) > 1:
                self.tokens += [("NOT", "-"), ("word", word[1:])]
            elif word == "-" and text[match.end() : match.end() + 1] in {'"', "(", "“"}:
                self.tokens.append(("NOT", "-"))
            elif re.search(r"\w", word):
                self.tokens.append(("word", word))
        if len(self.tokens) > _MAX_WORDS:
            raise AppError("That is too long to search for. Use fewer words.")
        self.place = 0

    def _next(self) -> str:
        """Look at the kind of the next token."""
        return self.tokens[self.place][0] if self.place < len(self.tokens) else ""

    def parse(self) -> Node | None:
        """Read the whole query."""
        if all(kind in "()" for kind, _ in self.tokens):  # Nothing but punctuation.
            return None
        result = self._any()
        if self._next() == ")":
            raise AppError("There is a ) without a ( before it.")
        return result

    def _any(self) -> Node:
        """Read parts separated by OR."""
        parts = [self._all()]
        while self._next() == "OR":
            self.place += 1
            parts.append(self._all())
        return parts[0] if len(parts) == 1 else Group("or", tuple(parts))

    def _all(self) -> Node:
        """Read parts separated by AND or by nothing."""
        parts = [self._one()]
        while self._next() not in {"", "OR", ")"}:
            if self._next() == "AND":
                self.place += 1
            parts.append(self._one())
        return parts[0] if len(parts) == 1 else Group("and", tuple(parts))

    def _one(self) -> Node:
        """Read a word, a phrase, something in brackets, or NOT and what follows it."""
        kind = self._next()
        if kind in {"", "AND", "OR", ")"}:
            before = self.tokens[self.place - 1][1] if self.place else kind
            raise AppError(f"A word is missing next to {before}.")
        text = self.tokens[self.place][1]
        self.place += 1
        if kind == "NOT":
            return Group("not", (self._one(),))
        if kind == "(":
            inner = self._any()
            if self._next() != ")":
                raise AppError("There is a ( without a ) after it.")
            self.place += 1
            return inner
        if kind == "word" and text.endswith("*") and len(re.sub(r"\W", "", text)) > 1:
            return Leaf(re.sub(r"\W", "", fold(text)), prefix=True)
        return Leaf(text, phrase=kind == "phrase")


def parse(text: str) -> Node | None:
    """Read search words.

    Args:
        text: As typed. Words without an operator between them must all match.

    Returns:
        What to look for, or None if there are no words in it.

    Raises:
        AppError: If brackets or operators do not add up.
    """
    return _Parser(text).parse()


def _phrase(text: str) -> ColumnElement[Any]:
    """Match words that stand next to each other."""
    return func.phraseto_tsquery(cast(get_settings().search.language, REGCONFIG), fold(text))


def to_query(node: Node) -> ColumnElement[Any]:
    """Turn search words into a PostgreSQL text query.

    Args:
        node: What to look for.

    Returns:
        A ``tsquery`` expression.
    """
    if isinstance(node, Leaf):
        if node.prefix:
            language = cast(get_settings().search.language, REGCONFIG)
            return func.to_tsquery(language, f"{node.text}:*")
        return reduce(lambda a, b: a.op("||")(b), map(_phrase, variants(node.text)))
    parts = [to_query(part) for part in node.parts]
    if node.how == "not":
        return func.tsquery_not(parts[0])
    sign = "||" if node.how == "or" else "&&"
    return reduce(lambda a, b: a.op(sign)(b), parts)


def plain_words(node: Node) -> list[str] | None:
    """Give the words of a query that is only words, for matching parts of names.

    Args:
        node: What to look for.

    Returns:
        The words, or None if the query has phrases or operators.
    """
    parts = node.parts if isinstance(node, Group) and node.how == "and" else (node,)
    words: list[str] = []
    for part in parts:
        if not isinstance(part, Leaf) or part.phrase or part.prefix:
            return None
        words += normalize(part.text).split()
    return words


def wanted(node: Node) -> Iterator[Leaf]:
    """List every word and phrase that a match may contain, leaving out what NOT excludes.

    Args:
        node: What to look for.

    Yields:
        Each of them.
    """
    if isinstance(node, Leaf):
        yield node
    elif node.how != "not":
        for part in node.parts:
            yield from wanted(part)


def _loose(word: str) -> str:
    """Match a word with other endings, roughly as the database does."""
    if "&" in word:
        return re.escape(word).replace("\\&", r"\s?&\s?").replace("&", r"\s?&\s?")
    stem = _ENDINGS.sub("", word)
    return re.escape(stem if len(stem) >= _MIN_STEM else word) + (
        r"\w*" if len(stem) >= _MIN_STEM else r"(?:s|es)?"
    )


def pattern(leaf: Leaf) -> re.Pattern[str]:
    """Build a pattern that finds a word or phrase in text, for showing why it matched.

    Args:
        leaf: The word or phrase.

    Returns:
        A pattern that ignores case.
    """
    if leaf.prefix:
        return re.compile(rf"\b{re.escape(leaf.text)}\w*", re.IGNORECASE)
    options = [
        r"\W+".join(_loose(word) for word in re.findall(r"\w&\w|\w+", text))
        for text in variants(leaf.text)
    ]
    return re.compile(rf"\b(?:{'|'.join(filter(None, options)) or '(?!)'})", re.IGNORECASE)


def mark(text: str, patterns: list[re.Pattern[str]]) -> list[tuple[str, bool]]:
    """Cut text into pieces that match and pieces that do not.

    Args:
        text: Any text.
        patterns: What to look for.

    Returns:
        The pieces in order, each with whether it is a match.
    """
    hit = [False] * len(text)
    for found in patterns:
        for match in found.finditer(text):
            hit[match.start() : match.end()] = [True] * (match.end() - match.start())
    return [
        ("".join(char for char, _ in piece), marked)
        for marked, piece in groupby(zip(text, hit, strict=True), key=lambda pair: pair[1])
    ]
