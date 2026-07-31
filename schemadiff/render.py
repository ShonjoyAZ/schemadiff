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


class Style:
    """Minimal ANSI helper; ``Style(False)`` produces pure text."""

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled

    def paint(self, code: str, text: str) -> str:
        """Wrap ``text`` in ``code`` when colour is on."""
        return f"\x1b[{code}m{text}{RESET}" if self.enabled and code else text

    def bold(self, text: str) -> str:
        """Bold text."""
        return self.paint("1", text)

    def dim(self, text: str) -> str:
        """Dim text."""
        return self.paint("2", text)

    def good(self, text: str) -> str:
        """Green text."""
        return self.paint("32", text)

    def bad(self, text: str) -> str:
        """Red text."""
        return self.paint("31", text)

    def warn(self, text: str) -> str:
        """Yellow text."""
        return self.paint("33", text)

    def kind(self, kind: ChangeKind | str, text: str | None = None) -> str:
        """Colour text by change kind."""
        value = kind.value if isinstance(kind, ChangeKind) else str(kind)
        return self.paint(KIND_CODES.get(value, "0"), text if text is not None else value)


def strip_ansi(text: str) -> str:
    """Remove ANSI escapes."""
    return ANSI_RE.sub("", text)


def visible_width(text: str) -> int:
    """Length ignoring colour escapes."""
    return len(strip_ansi(text))


def truncate(text: str, width: int) -> str:
    """Cut to ``width`` visible characters with an ellipsis."""
    if width <= 0:
        return ""
    if visible_width(text) <= width:
        return text
    plain = strip_ansi(text)
    return "…" if width == 1 else plain[: width - 1] + "…"


def pad(text: str, width: int, *, right: bool = False) -> str:
    """Pad to ``width`` visible characters."""
    gap = max(0, width - visible_width(text))
    return (" " * gap + truncate(text, width)) if right else (truncate(text, width) + " " * gap)


def resolve_width(explicit: int | None, *, default: int = 100, minimum: int = 32, maximum: int = 200) -> int:
    """Clamp an explicit width, falling back to ``default``."""
    width = explicit if explicit else default
    return max(minimum, min(maximum, int(width)))


