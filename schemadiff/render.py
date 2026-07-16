"""Output: terminal tables, JSON, Markdown and the exit-code contract.

Exit codes are part of the interface, so they live here next to the renderers
that explain them: ``0`` identical, ``1`` differences found, ``2`` error.

Every renderer takes a ``width`` and degrades in clear steps: the note column
goes first, then the before/after columns, so a diff still reads on an
80-column terminal and never overflows a 40-column one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence

from .compare import ChangeKind, DiffReport, SchemaDiff, TableStatus
from .migrate import HeaderMapping
from .model import Table

EXIT_IDENTICAL = 0
EXIT_DIFFERENCES = 1
EXIT_ERROR = 2

RESET = "\x1b[0m"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
KIND_CODES: dict[str, str] = {
    "renamed": "36",
    "retyped": "33",
    "added": "32",
    "removed": "31",
}
KIND_LABELS: dict[str, str] = {
    "renamed": "renamed",
    "retyped": "retyped",
    "added": "added",
    "removed": "removed",
}


