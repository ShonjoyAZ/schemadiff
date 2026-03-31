"""The diff engine: added, removed, retyped and renamed columns.

Matching happens in three passes, and the result never depends on the order of
the columns in either file:

1. **same name** — the columns are compared; a different canonical type (or
   nullability) is a ``retyped`` change, otherwise the column is unchanged;
2. **rename detection** — every leftover old column is scored against every
   leftover new column using name similarity plus type compatibility, and the
   best pairs above the threshold are accepted greedily (ties broken by name,
   so the outcome is deterministic);
3. **the rest** — whatever is still unpaired is ``removed`` or ``added``.

A column that was renamed *and* changed type stays a single ``renamed`` change
with ``retyped=True``, because two separate rows would hide the connection.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from .errors import CompareError
from .infer import compatibility, describe_change, normalize_type
from .model import Column, Schema, Table
from .similarity import name_similarity

DEFAULT_RENAME_THRESHOLD = 0.62
MIN_NAME_SIMILARITY = 0.40
NAME_WEIGHT = 0.6
TYPE_WEIGHT = 0.4


class ChangeKind(str, Enum):
    """The four things that can happen to a column."""

    RENAMED = "renamed"
    RETYPED = "retyped"
    ADDED = "added"
    REMOVED = "removed"

    @property
    def symbol(self) -> str:
        """One character glyph used by the renderer."""
        return {"renamed": "→", "retyped": "~", "added": "+", "removed": "-"}[self.value]

    @property
    def rank(self) -> int:
        """Presentation order: renames first, removals last."""
        return {"renamed": 0, "retyped": 1, "added": 2, "removed": 3}[self.value]


class TableStatus(str, Enum):
    """Whether a table was compared, or only exists on one side."""

    COMPARED = "compared"
    ADDED = "added"
    REMOVED = "removed"


