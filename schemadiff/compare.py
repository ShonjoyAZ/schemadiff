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


@dataclass(frozen=True)
class ColumnChange:
    """One difference between two tables."""

    kind: ChangeKind
    old: Column | None = None
    new: Column | None = None
    similarity: float = 0.0
    note: str = ""

    @property
    def name(self) -> str:
        """Name in the *after* schema where it exists, else the old name."""
        if self.new is not None:
            return self.new.name
        if self.old is not None:
            return self.old.name
        return "?"  # pragma: no cover - construction forbids this

    @property
    def retyped(self) -> bool:
        """True when a rename also changed the type."""
        return (
            self.kind is ChangeKind.RENAMED
            and self.old is not None
            and self.new is not None
            and self.old.type != self.new.type
        )

    @property
    def description(self) -> str:
        """Short sentence describing the change."""
        if self.kind is ChangeKind.ADDED and self.new is not None:
            return f"new column {self.new.definition}"
        if self.kind is ChangeKind.REMOVED and self.old is not None:
            return f"dropped column {self.old.definition}"
        if self.kind is ChangeKind.RETYPED and self.old is not None and self.new is not None:
            return f"{self.old.type} → {self.new.type}"
        if self.old is not None and self.new is not None:
            return f"{self.old.name} → {self.new.name}"
        return self.kind.value  # pragma: no cover - defensive

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view, using ``null`` for the side that is missing."""
        return {
            "kind": self.kind.value,
            "column": self.name,
            "old": self.old.to_dict() if self.old else None,
            "new": self.new.to_dict() if self.new else None,
            "similarity": round(self.similarity, 3),
            "retyped": self.retyped,
            "note": self.note,
        }


@dataclass(frozen=True)
class SchemaDiff:
    """The result of comparing two tables."""

    left: Table
    right: Table
    changes: tuple[ColumnChange, ...] = ()
    rename_threshold: float = DEFAULT_RENAME_THRESHOLD

    @property
    def added(self) -> tuple[ColumnChange, ...]:
        """Columns only present in the right table."""
        return tuple(change for change in self.changes if change.kind is ChangeKind.ADDED)

    @property
    def removed(self) -> tuple[ColumnChange, ...]:
        """Columns only present in the left table."""
        return tuple(change for change in self.changes if change.kind is ChangeKind.REMOVED)

    @property
    def retyped(self) -> tuple[ColumnChange, ...]:
        """Columns that kept their name but changed type."""
        return tuple(change for change in self.changes if change.kind is ChangeKind.RETYPED)

    @property
    def renamed(self) -> tuple[ColumnChange, ...]:
        """Columns that were paired by the similarity heuristic."""
        return tuple(change for change in self.changes if change.kind is ChangeKind.RENAMED)

    @property
    def identical(self) -> bool:
        """True when nothing changed at all."""
        return not self.changes

    @property
    def exit_code(self) -> int:
        """``0`` when identical, ``1`` when there are differences."""
        return 0 if self.identical else 1

    def counts(self) -> dict[str, int]:
        """Counts keyed by change kind, in presentation order."""
        summary = {"added": 0, "removed": 0, "retyped": 0, "renamed": 0}
        for change in self.changes:
            summary[change.kind.value] += 1
        return summary

    def summary(self) -> str:
        """``1 renamed, 1 retyped, 1 added`` style one-liner."""
        parts = [f"{count} {kind}" for kind, count in self.counts().items() if count]
        return ", ".join(parts) if parts else "identical"

    def change_for(self, name: str) -> ColumnChange | None:
        """The change whose column is called ``name``."""
        for change in self.changes:
            if change.name == name:
                return change
        return None

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view."""
        return {
            "left": self.left.to_dict(),
            "right": self.right.to_dict(),
            "identical": self.identical,
            "summary": self.summary(),
            "counts": self.counts(),
            "changes": [change.to_dict() for change in self.changes],
        }


@dataclass(frozen=True)
class TableChange:
    """One table's part of a multi-table comparison."""

    name: str
    status: TableStatus
    diff: SchemaDiff | None = None
    table: Table | None = None

    @property
    def identical(self) -> bool:
        """True only for compared tables with no changes."""
        return self.status is TableStatus.COMPARED and self.diff is not None and self.diff.identical

    def column_changes(self) -> tuple[ColumnChange, ...]:
        """Column changes, empty for added/removed tables."""
        return self.diff.changes if self.diff is not None else ()

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view."""
        payload: dict[str, Any] = {"table": self.name, "status": self.status.value}
        if self.table is not None:
            payload["columns"] = [column.to_dict() for column in self.table.columns]
        if self.diff is not None:
            payload["summary"] = self.diff.summary()
            payload["changes"] = [change.to_dict() for change in self.diff.changes]
        return payload


@dataclass(frozen=True)
class DiffReport:
    """The result of comparing two schemas."""

    tables: tuple[TableChange, ...] = ()
    left_source: str | None = None
    right_source: str | None = None
    rename_threshold: float = DEFAULT_RENAME_THRESHOLD

    @property
    def added_tables(self) -> tuple[str, ...]:
        """Tables only present on the right."""
        return tuple(t.name for t in self.tables if t.status is TableStatus.ADDED)

    @property
    def removed_tables(self) -> tuple[str, ...]:
        """Tables only present on the left."""
        return tuple(t.name for t in self.tables if t.status is TableStatus.REMOVED)

    @property
    def diffs(self) -> tuple[SchemaDiff, ...]:
        """Every compared table diff."""
        return tuple(t.diff for t in self.tables if t.diff is not None)

    @property
    def identical(self) -> bool:
        """True when no table was added or removed and no column changed."""
        if self.added_tables or self.removed_tables:
            return False
        return all(diff.identical for diff in self.diffs)

    @property
    def exit_code(self) -> int:
        """``0`` when identical, ``1`` when there are differences."""
        return 0 if self.identical else 1

    def counts(self) -> dict[str, int]:
        """Column change counts summed over every compared table."""
        totals = {"added": 0, "removed": 0, "retyped": 0, "renamed": 0}
        for diff in self.diffs:
            for kind, count in diff.counts().items():
                totals[kind] += count
        return totals

    def changes(self) -> tuple[ColumnChange, ...]:
        """Every column change, in table order."""
        collected: list[ColumnChange] = []
        for table in self.tables:
            collected.extend(table.column_changes())
        return tuple(collected)

    def summary(self) -> str:
        """One-line description of the whole comparison."""
        counts = self.counts()
        parts = [f"{count} {kind}" for kind, count in counts.items() if count]
        if self.added_tables:
            parts.append(f"{len(self.added_tables)} table(s) added")
        if self.removed_tables:
            parts.append(f"{len(self.removed_tables)} table(s) removed")
        return ", ".join(parts) if parts else "identical"

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view, including both sources and exit code."""
        return {
            "left_source": self.left_source,
            "right_source": self.right_source,
            "identical": self.identical,
            "exit_code": self.exit_code,
            "summary": self.summary(),
            "counts": self.counts(),
            "added_tables": list(self.added_tables),
            "removed_tables": list(self.removed_tables),
            "tables": [table.to_dict() for table in self.tables],
        }


def pair_score(old: Column, new: Column) -> tuple[float, float]:
    """``(combined score, name similarity)`` for a possible rename."""
    similarity = name_similarity(old.name, new.name)
    score = NAME_WEIGHT * similarity + TYPE_WEIGHT * compatibility(old.type, new.type)
    return score, similarity


def diff_tables(
    left: Table,
    right: Table,
    *,
    rename_threshold: float = DEFAULT_RENAME_THRESHOLD,
    detect_renames: bool = True,
) -> SchemaDiff:
    """Compare two tables and classify every difference."""
    if not 0.0 <= rename_threshold <= 1.0:
        raise CompareError(f"rename threshold must be within 0..1, got {rename_threshold}")
    left_by_name = {column.name: column for column in left.columns}
    right_by_name = {column.name: column for column in right.columns}
    changes: list[ColumnChange] = []

    for name, old in left_by_name.items():
        new = right_by_name.get(name)
        if new is None:
            continue
        if normalize_type(old.type) != normalize_type(new.type):
            changes.append(
                ColumnChange(
                    kind=ChangeKind.RETYPED,
                    old=old,
                    new=new,
                    note=describe_change(old.type, new.type),
                )
            )
        elif old.nullable != new.nullable:
            direction = "NOT NULL → nullable" if old.nullable is False else "nullable → NOT NULL"
            changes.append(
                ColumnChange(kind=ChangeKind.RETYPED, old=old, new=new, note=direction)
            )

    left_only = [column for name, column in left_by_name.items() if name not in right_by_name]
    right_only = [column for name, column in right_by_name.items() if name not in left_by_name]

    matched_old: set[str] = set()
    matched_new: set[str] = set()
    if detect_renames:
        candidates: list[tuple[float, float, Column, Column]] = []
        for old in left_only:
            for new in right_only:
                score, similarity = pair_score(old, new)
                if similarity >= MIN_NAME_SIMILARITY and score >= rename_threshold:
                    candidates.append((score, similarity, old, new))
        candidates.sort(key=lambda item: (-item[0], item[2].name, item[3].name))
        for _score, similarity, old, new in candidates:
            if old.name in matched_old or new.name in matched_new:
                continue
            matched_old.add(old.name)
            matched_new.add(new.name)
            note = f"was {old.name}; similarity {similarity:.2f}"
            if old.type != new.type:
                note += f"; {describe_change(old.type, new.type)}"
            if old.nullable != new.nullable:
                note += "; nullability changed"
            changes.append(
                ColumnChange(
                    kind=ChangeKind.RENAMED,
                    old=old,
                    new=new,
                    similarity=similarity,
                    note=note,
                )
            )

    for old in left_only:
        if old.name not in matched_old:
            note = "nullable" if old.nullable else "no empty values"
            changes.append(ColumnChange(kind=ChangeKind.REMOVED, old=old, note=note))
    for new in right_only:
        if new.name not in matched_new:
            note = "nullable" if new.nullable else "NOT NULL: backfill before adding"
            changes.append(ColumnChange(kind=ChangeKind.ADDED, new=new, note=note))

    ordered = sorted(changes, key=lambda change: (change.kind.rank, change.name))
    return SchemaDiff(
        left=left,
        right=right,
        changes=tuple(ordered),
        rename_threshold=rename_threshold,
    )


def diff_schemas(
    left: Schema | Table,
    right: Schema | Table,
    *,
    rename_threshold: float = DEFAULT_RENAME_THRESHOLD,
    detect_renames: bool = True,
) -> DiffReport:
    """Compare two schemas (or two tables) and report per table."""
    if not 0.0 <= rename_threshold <= 1.0:
        raise CompareError(f"rename threshold must be within 0..1, got {rename_threshold}")
    left_schema = Schema.from_table(left) if isinstance(left, Table) else left
    right_schema = Schema.from_table(right) if isinstance(right, Table) else right
    if not left_schema.tables or not right_schema.tables:
        raise CompareError("both sides need at least one table")

    if len(left_schema.tables) == 1 and len(right_schema.tables) == 1:
        left_table = left_schema.tables[0]
        right_table = right_schema.tables[0]
        diff = diff_tables(
            left_table,
            right_table,
            rename_threshold=rename_threshold,
            detect_renames=detect_renames,
        )
        return DiffReport(
            tables=(TableChange(name=right_table.name, status=TableStatus.COMPARED, diff=diff),),
            left_source=left_schema.source,
            right_source=right_schema.source,
            rename_threshold=rename_threshold,
        )

    entries: list[TableChange] = []
    for name in sorted({*left_schema.names, *right_schema.names}):
        left_table = left_schema.table(name)
        right_table = right_schema.table(name)
        if left_table is None and right_table is not None:
            entries.append(TableChange(name=name, status=TableStatus.ADDED, table=right_table))
        elif right_table is None and left_table is not None:
            entries.append(TableChange(name=name, status=TableStatus.REMOVED, table=left_table))
        elif left_table is not None and right_table is not None:
            diff = diff_tables(
                left_table,
                right_table,
                rename_threshold=rename_threshold,
                detect_renames=detect_renames,
            )
            entries.append(TableChange(name=name, status=TableStatus.COMPARED, diff=diff))
    return DiffReport(
        tables=tuple(entries),
        left_source=left_schema.source,
        right_source=right_schema.source,
        rename_threshold=rename_threshold,
    )
