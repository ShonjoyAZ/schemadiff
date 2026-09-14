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


