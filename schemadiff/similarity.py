"""Name similarity, the signal behind rename detection.

Rename detection compares the *name* of a column that disappeared with the name
of one that appeared.  Good scores look like ``cust_id`` → ``customer_id`` or
``user`` → ``user_id``; bad ones like ``fax`` → ``loyalty_tier`` stay near zero.

Four signals are blended:

* **character similarity** — normalised Levenshtein distance,
* **token overlap** — fuzzy word overlap over snake_case, kebab-case and
  camelCase, so ``cust`` matches ``customer`` (an abbreviation counts as 0.7),
* **containment** — a bonus when every word of one name matches a word of the
  other,
* **prefix** — a bonus for long shared prefixes.

``compare`` multiplies this with a type-compatibility score, so a rename that
also changes the type has to be convincing on the name alone.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from functools import lru_cache

_SPLIT_RE = re.compile(r"[^A-Za-z0-9]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_ACRONYM_RE = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])")

W_NAME = 0.45
W_TOKENS = 0.30
W_CONTAINS = 0.15
W_PREFIX = 0.10
ABBREVIATION_SCORE = 0.7


def tokens(name: str) -> tuple[str, ...]:
    """Split a column name into lowercase words.

    >>> tokens("customer_id")
    ('customer', 'id')
    >>> tokens("HTTPStatusCode")
    ('http', 'status', 'code')
    """
    spaced = _CAMEL_RE.sub(" ", _ACRONYM_RE.sub(" ", name.strip()))
    return tuple(part.lower() for part in _SPLIT_RE.split(spaced) if part)


def levenshtein(left: str, right: str, *, max_cost: int | None = None) -> int:
    """Edit distance, optionally stopping once ``max_cost`` is exceeded.

    >>> levenshtein("kitten", "sitting")
    3
    """
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    if max_cost is not None and abs(len(left) - len(right)) > max_cost:
        return max_cost + 1
    previous = list(range(len(right) + 1))
    for row, left_char in enumerate(left, start=1):
        current = [row]
        best = row
        for column, right_char in enumerate(right, start=1):
            cost = 0 if left_char == right_char else 1
            value = min(
                previous[column] + 1,
                current[column - 1] + 1,
                previous[column - 1] + cost,
            )
            current.append(value)
            best = min(best, value)
        if max_cost is not None and best > max_cost:
            return max_cost + 1
        previous = current
    return previous[-1]


def jaccard(left: Sequence[str], right: Sequence[str]) -> float:
    """Jaccard similarity of two token sequences (``1.0`` when both empty)."""
    first, second = set(left), set(right)
    if not first and not second:
        return 1.0
    if not first or not second:
        return 0.0
    return len(first & second) / len(first | second)


def common_prefix_ratio(left: str, right: str) -> float:
    """Length of the shared prefix over the longer string."""
    limit = min(len(left), len(right))
    length = 0
    while length < limit and left[length] == right[length]:
        length += 1
    longest = max(len(left), len(right), 1)
    return length / longest


def token_match(left: str, right: str) -> float:
    """How well two words match: exact, abbreviation prefix, or nothing.

    >>> token_match("cust", "customer")
    0.7
    >>> token_match("fax", "status")
    0.0
    """
    if left == right:
        return 1.0
    short, long = (left, right) if len(left) <= len(right) else (right, left)
    if len(short) >= 3 and long.startswith(short):
        return ABBREVIATION_SCORE
    return 0.0


def token_overlap(left: Sequence[str], right: Sequence[str]) -> float:
    """Fuzzy overlap of two word sequences, in ``0.0``…``1.0``."""
    first, second = list(left), list(right)
    if not first and not second:
        return 1.0
    if not first or not second:
        return 0.0
    used: set[int] = set()
    total = 0.0
    for token in first:
        best = 0.0
        best_index: int | None = None
        for index, other in enumerate(second):
            if index in used:
                continue
            score = token_match(token, other)
            if score > best:
                best, best_index = score, index
        if best_index is not None and best > 0.0:
            used.add(best_index)
            total += best
    return total / max(len(first), len(second))


def contains_tokens(left: Sequence[str], right: Sequence[str]) -> bool:
    """True when every word of one name matches a word of the other."""
    first, second = list(left), list(right)
    if not first or not second:
        return False

    def covers(small: Sequence[str], big: Sequence[str]) -> bool:
        return all(any(token_match(token, other) >= ABBREVIATION_SCORE for other in big) for token in small)

    return covers(first, second) or covers(second, first)


@lru_cache(maxsize=4096)
def name_similarity(left: str, right: str) -> float:
    """Similarity of two column names in ``0.0``…``1.0``.

    >>> round(name_similarity("cust_id", "customer_id"), 3)
    0.727
    >>> name_similarity("fax", "loyalty_tier")
    0.0
    """
    first = left.strip().lower()
    second = right.strip().lower()
    if not first or not second:
        return 0.0
    if first == second:
        return 1.0
    first_tokens, second_tokens = tokens(left), tokens(right)
    edit = levenshtein(first, second)
    character = 1.0 - edit / max(len(first), len(second))
    overlap = token_overlap(first_tokens, second_tokens)
    containment = 1.0 if contains_tokens(first_tokens, second_tokens) else 0.0
    prefix = common_prefix_ratio(first, second)
    score = (
        W_NAME * character + W_TOKENS * overlap + W_CONTAINS * containment + W_PREFIX * prefix
    )
    return min(1.0, max(0.0, score))


def best_match(name: str, candidates: Iterable[str]) -> tuple[str, float] | None:
    """Highest scoring candidate for ``name``, ties broken alphabetically."""
    scored = [(candidate, name_similarity(name, candidate)) for candidate in candidates]
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored[0]


def ranked_matches(name: str, candidates: Iterable[str]) -> list[tuple[str, float]]:
    """All candidates with their score, best first."""
    scored = [(candidate, name_similarity(name, candidate)) for candidate in candidates]
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored
