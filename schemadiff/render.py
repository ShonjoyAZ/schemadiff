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


def table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    width: int = 100,
    align_right: Iterable[int] = (),
    style: Style | None = None,
    separator: bool = True,
) -> str:
    """Aligned table that shrinks its widest column until it fits ``width``."""
    style = style or Style(False)
    right = set(align_right)
    widths = [visible_width(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], visible_width(cell))
    while sum(widths) + 2 * (len(widths) - 1) > width:
        widest = max(range(len(widths)), key=lambda index: widths[index])
        if widths[widest] <= 6:
            break
        widths[widest] -= 1

    last = len(widths) - 1

    def render(text: str, index: int) -> str:
        if index == last:
            return truncate(text, widths[index])
        return pad(text, widths[index], right=index in right)

    lines = [style.bold("  ".join(render(header, index) for index, header in enumerate(headers)))]
    if separator:
        lines.append(style.dim("  ".join("─" * widths[index] for index in range(len(widths)))))
    for row in rows:
        lines.append("  ".join(render(cell, index) for index, cell in enumerate(row)))
    return "\n".join(lines)


def heading(title: str, *, width: int = 44, style: Style | None = None) -> str:
    """A dim section heading padded to ``width``, shortening long titles."""
    style = style or Style(False)
    if len(title) + 5 > width:
        title = truncate(title, max(1, width - 6))
    prefix = f"── {title} "
    return style.dim(prefix + "─" * max(0, width - len(prefix)))


def summary_line(diff: SchemaDiff) -> str:
    """``2 added, 1 removed, 1 retyped, 1 renamed`` for one table."""
    counts = diff.counts()
    parts = [f"{count} {kind}" for kind, count in counts.items() if count]
    return ", ".join(parts) if parts else "no differences"


def _change_label(change_kind: ChangeKind) -> str:
    return f"{change_kind.symbol} {KIND_LABELS[change_kind.value]}"


def _shape(column) -> str:
    """Type and nullability of a column, used in the Before/After columns."""
    if column is None:
        return "-"
    return column.type + ("" if column.nullable else " NOT NULL")


def change_rows(diff: SchemaDiff, *, width: int = 100, style: Style | None = None) -> tuple[list[str], list[list[str]]]:
    """Headers and rows for a diff table, trimmed to what fits ``width``."""
    style = style or Style(False)
    wide = width >= 96
    medium = width >= 66

    headers = ["Change", "Column"]
    if medium:
        headers += ["Before", "After"]
    if wide:
        headers.append("Note")
    if not medium:
        headers.append("Detail")

    rows: list[list[str]] = []
    for change in diff.changes:
        before = _shape(change.old)
        after = _shape(change.new)
        note = change.note or change.description
        row = [style.kind(change.kind, _change_label(change.kind)), change.name]
        if medium:
            row += [before, after]
        if wide:
            row.append(note)
        if not medium:
            row.append(f"{before} → {after}")
        rows.append(row)
    return headers, rows


def render_diff(
    diff: SchemaDiff,
    *,
    width: int = 100,
    style: Style | None = None,
    title: str | None = None,
) -> str:
    """Render one table comparison."""
    style = style or Style(False)
    header = title or f"{diff.left.name} → {diff.right.name}"
    lines = [
        f"{style.bold('schemadiff')} {truncate(header, max(10, width - 12))}",
        style.dim(
            truncate(f"{len(diff.left)} → {len(diff.right)} columns · {diff.summary()}", width)
        ),
        "",
    ]
    if diff.identical:
        lines.append(style.good("identical: no column was added, removed, retyped or renamed"))
        return "\n".join(lines)
    headers, rows = change_rows(diff, width=width, style=style)
    lines.append(table(headers, rows, width=width, style=style))
    return "\n".join(lines)


def render_report(report: DiffReport, *, width: int = 100, style: Style | None = None) -> str:
    """Render a whole comparison, one block per table."""
    style = style or Style(False)
    left = report.left_source or "left"
    right = report.right_source or "right"
    budget = max(10, width - len("schemadiff ") - len(" → "))
    half = budget // 2
    lines = [
        f"{style.bold('schemadiff')} {truncate(left, half)} → {truncate(right, budget - half)}",
        style.dim(truncate(f"summary: {report.summary()}", width)),
        "",
    ]
    for entry in report.tables:
        if entry.status is TableStatus.ADDED:
            columns = ", ".join(column.name for column in (entry.table.columns if entry.table else ()))
            lines.append(truncate(style.good(f"+ table {entry.name} added ({columns or 'no columns'})"), width))
            lines.append("")
            continue
        if entry.status is TableStatus.REMOVED:
            columns = ", ".join(column.name for column in (entry.table.columns if entry.table else ()))
            lines.append(truncate(style.bad(f"- table {entry.name} removed ({columns or 'no columns'})"), width))
            lines.append("")
            continue
        if entry.diff is None:  # pragma: no cover - compared entries always carry a diff
            continue
        left_name = entry.diff.left.name
        right_name = entry.diff.right.name
        label = left_name if left_name == right_name else f"{left_name} → {right_name}"
        lines.append(heading(f"table {label}", width=width, style=style))
        headers, rows = change_rows(entry.diff, width=width, style=style)
        if entry.diff.identical:
            lines.append(style.good("no differences"))
        else:
            lines.append(table(headers, rows, width=width, style=style))
        lines.append("")
    if report.identical:
        lines.append(style.good("schemas are identical"))
    else:
        lines.append(style.dim(f"exit code {report.exit_code} - {exit_label(report.exit_code)}"))
    return "\n".join(lines).rstrip()


def render_json(report: DiffReport) -> str:
    """The comparison as indented JSON."""
    return json.dumps(report.to_dict(), indent=2, sort_keys=False)


def markdown_rows(diff: SchemaDiff) -> list[str]:
    """Markdown table rows for a diff, without colour."""
    lines = ["| Change | Column | Before | After | Note |", "| --- | --- | --- | --- | --- |"]
    for change in diff.changes:
        before = _shape(change.old)
        after = _shape(change.new)
        note = change.note or change.description
        label = f"{change.kind.symbol} {change.kind.value}"
        lines.append(f"| {label} | `{change.name}` | `{before}` | `{after}` | {note} |")
    return lines


def render_markdown(report: DiffReport) -> str:
    """The comparison as a Markdown report."""
    lines = [
        "# Schema diff",
        "",
        f"**From:** `{report.left_source or 'left'}`  ",
        f"**To:** `{report.right_source or 'right'}`",
        "",
        f"**Summary:** {report.summary()}",
        "",
    ]
    for entry in report.tables:
        if entry.status is TableStatus.ADDED:
            lines += [f"## `{entry.name}` - table added", ""]
            if entry.table is not None:
                lines += ["| Column | Type | Nullable |", "| --- | --- | --- |"]
                lines += [
                    f"| `{column.name}` | {column.type} | {'yes' if column.nullable else 'no'} |"
                    for column in entry.table.columns
                ]
                lines.append("")
            continue
        if entry.status is TableStatus.REMOVED:
            lines += [f"## `{entry.name}` - table removed", ""]
            if entry.table is not None:
                lines += ["| Column | Type | Nullable |", "| --- | --- | --- |"]
                lines += [
                    f"| `{column.name}` | {column.type} | {'yes' if column.nullable else 'no'} |"
                    for column in entry.table.columns
                ]
                lines.append("")
            continue
        lines += [f"## `{entry.name}`", ""]
        if entry.diff is None:  # pragma: no cover - compared entries always carry a diff
            continue
        if entry.diff.identical:
            lines += ["No differences.", ""]
            continue
        lines += markdown_rows(entry.diff)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_inferred(source_table: Table, *, width: int = 100, style: Style | None = None) -> str:
    """Render one inferred table for the ``infer`` subcommand."""
    style = style or Style(False)
    source = source_table.source or "in-memory"
    rows_sampled = source_table.row_count if source_table.row_count is not None else "?"
    lines = [
        f"{style.bold('schemadiff')} {truncate(source_table.name, max(10, width - 20))}",
        style.dim(f"source: {source}"),
        style.dim(
            f"{len(source_table)} columns · "
            + ("declared schema" if source_table.row_count is None else f"{rows_sampled} rows sampled")
        ),
        "",
    ]
    headers = ["Column", "Type", "Nullable"]
    if width >= 70:
        headers.append("Notes")
    rows: list[list[str]] = []
    for column in source_table.columns:
        row = [column.name, column.type, "yes" if column.nullable else "no"]
        if width >= 70:
            notes = []
            sql_type = column.metadata.get("sql_type")
            if sql_type:
                notes.append(f"declared {sql_type}")
            if column.nullable:
                notes.append("has empty values")
            row.append("; ".join(notes) or "-")
        rows.append(row)
    lines.append(table(headers, rows, width=width, style=style))
    return "\n".join(lines)


def render_headers(mapping: HeaderMapping, *, width: int = 100, style: Style | None = None) -> str:
    """Render the CSV header mapping as a table."""
    style = style or Style(False)
    if mapping.empty:
        return style.good("header is unchanged")
    rows = mapping.rows()
    rendered = [[action, before, after] for action, before, after in rows]
    return table(["Action", "Before", "After"], rendered, width=width, style=style)


def render_type_lattice(rows: Sequence[tuple[str, str, str]], *, width: int = 100, style: Style | None = None) -> str:
    """Render the type-lattice documentation table."""
    style = style or Style(False)
    return table(
        ["Type", "Accepted values", "Widens to"],
        [list(row) for row in rows],
        width=width,
        style=style,
    )


def exit_label(code: int) -> str:
    """Explain an exit code."""
    return {
        EXIT_IDENTICAL: "identical",
        EXIT_DIFFERENCES: "differences found",
        EXIT_ERROR: "error",
    }.get(code, "unknown")
