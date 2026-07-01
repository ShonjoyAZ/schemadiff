"""Turn a diff into something you can actually run.

Two outputs live here:

* SQL suggestions — ``ALTER TABLE`` statements for added, removed, retyped and
  renamed columns, plus ``CREATE``/``DROP TABLE`` for tables that appeared or
  vanished.  PostgreSQL, MySQL and SQLite each get the syntax they understand;
  SQLite cannot retype a column, so it gets a table rebuild instead.
* a CSV header mapping — what to rename, drop and append when the same data is
  written with the new headers.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .compare import ChangeKind, DiffReport, SchemaDiff, TableStatus
from .errors import MigrationError
from .infer import NULL
from .model import Table

DIALECTS: tuple[str, ...] = ("postgres", "mysql", "sqlite")

SQL_TYPES: dict[str, dict[str, str]] = {
    "postgres": {
        "int": "INTEGER",
        "float": "DOUBLE PRECISION",
        "bool": "BOOLEAN",
        "date": "DATE",
        "datetime": "TIMESTAMP",
        "string": "TEXT",
        "json": "JSONB",
        NULL: "TEXT",
    },
    "mysql": {
        "int": "INT",
        "float": "DOUBLE",
        "bool": "TINYINT(1)",
        "date": "DATE",
        "datetime": "DATETIME",
        "string": "TEXT",
        "json": "JSON",
        NULL: "TEXT",
    },
    "sqlite": {
        "int": "INTEGER",
        "float": "REAL",
        "bool": "INTEGER",
        "date": "TEXT",
        "datetime": "TEXT",
        "string": "TEXT",
        "json": "TEXT",
        NULL: "TEXT",
    },
}


def check_dialect(dialect: str) -> str:
    """Validate a dialect name, returning it lower-cased."""
    cleaned = dialect.strip().lower()
    if cleaned not in DIALECTS:
        raise MigrationError(f"unknown dialect {dialect!r}: expected one of {', '.join(DIALECTS)}")
    return cleaned


def sql_type(canonical: str, dialect: str = "postgres") -> str:
    """SQL spelling for a canonical type in ``dialect``."""
    chosen = check_dialect(dialect)
    try:
        return SQL_TYPES[chosen][canonical]
    except KeyError as exc:
        raise MigrationError(f"no {chosen} type for canonical type {canonical!r}") from exc


def quote_identifier(name: str, dialect: str = "postgres") -> str:
    """Quote an identifier the way ``dialect`` expects."""
    chosen = check_dialect(dialect)
    if chosen == "mysql":
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'


def column_definition(column, dialect: str = "postgres") -> str:
    """``name type [NOT NULL]`` in dialect syntax."""
    chosen = check_dialect(dialect)
    rendered = f"{quote_identifier(column.name, chosen)} {sql_type(column.type, chosen)}"
    return rendered if column.nullable else rendered + " NOT NULL"


def create_table_statement(table: Table, dialect: str = "postgres") -> str:
    """A ``CREATE TABLE`` statement for ``table``."""
    chosen = check_dialect(dialect)
    body = ",\n    ".join(column_definition(column, chosen) for column in table.columns)
    return f"CREATE TABLE {quote_identifier(table.name, chosen)} (\n    {body}\n);"


def drop_table_statement(table_name: str, dialect: str = "postgres") -> str:
    """A ``DROP TABLE`` statement."""
    return f"DROP TABLE {quote_identifier(table_name, check_dialect(dialect))};"


def rebuild_statements(table: Table, dialect: str = "sqlite") -> list[str]:
    """SQLite cannot retype a column, so rebuild the table around the new shape."""
    chosen = check_dialect(dialect)
    if chosen != "sqlite":  # pragma: no cover - guarded by callers
        raise MigrationError("rebuild_statements is only meaningful for sqlite")
    temp = f"{table.name}__old"
    columns = ", ".join(quote_identifier(column.name, chosen) for column in table.columns)
    return [
        f"ALTER TABLE {quote_identifier(table.name, chosen)} RENAME TO {quote_identifier(temp, chosen)};",
        create_table_statement(table, chosen),
        f"INSERT INTO {quote_identifier(table.name, chosen)} ({columns}) "
        f"SELECT {columns} FROM {quote_identifier(temp, chosen)};",
        drop_table_statement(temp, chosen),
    ]


def _retype_statements(diff: SchemaDiff, column, dialect: str) -> list[str]:
    """Statements that change one column's type."""
    chosen = check_dialect(dialect)
    table = quote_identifier(diff.right.name, chosen)
    name = quote_identifier(column.name, chosen)
    target = sql_type(column.type, chosen)
    if chosen == "postgres":
        return [f"ALTER TABLE {table} ALTER COLUMN {name} TYPE {target} USING {name}::{target};"]
    if chosen == "mysql":
        return [f"ALTER TABLE {table} MODIFY COLUMN {name} {target};"]
    return rebuild_statements(diff.right, chosen)


def alter_statements(
    diff: SchemaDiff,
    *,
    dialect: str = "postgres",
    include_comments: bool = False,
) -> list[str]:
    """Every statement needed to turn ``diff.left`` into ``diff.right``."""
    chosen = check_dialect(dialect)
    table = quote_identifier(diff.right.name, chosen)
    statements: list[str] = []

    def block(comment: str, *clauses: str) -> None:
        if include_comments:
            statements.append(f"-- {comment}")
        statements.extend(clauses)

    def type_changes(change) -> bool:
        return bool(change.old and change.new and change.old.type != change.new.type)

    rebuild = chosen == "sqlite" and any(type_changes(change) for change in diff.changes)

    for change in diff.renamed:
        old, new = change.old, change.new
        if old is None or new is None:  # pragma: no cover - construction guarantees both
            continue
        comment = f"renamed {old.name} -> {new.name}"
        if old.type != new.type:
            comment += " (also retyped)"
        block(
            comment,
            f"ALTER TABLE {table} RENAME COLUMN "
            f"{quote_identifier(old.name, chosen)} TO {quote_identifier(new.name, chosen)};",
        )
        if type_changes(change) and not rebuild:
            statements.extend(_retype_statements(diff, new, chosen))

    for change in diff.retyped:
        old, new = change.old, change.new
        if old is None or new is None:  # pragma: no cover - construction guarantees both
            continue
        if old.type != new.type:
            if rebuild:
                continue
            block(f"retyped {new.name}: {change.note}")
            statements.extend(_retype_statements(diff, new, chosen))
            continue
        if include_comments:
            statements.append(f"-- nullability of {new.name}: {change.note}")
        name = quote_identifier(new.name, chosen)
        if chosen == "postgres":
            action = "DROP NOT NULL" if new.nullable else "SET NOT NULL"
            statements.append(f"ALTER TABLE {table} ALTER COLUMN {name} {action};")
        else:
            suffix = "" if new.nullable else " NOT NULL"
            statements.append(
                f"ALTER TABLE {table} MODIFY COLUMN {name} {sql_type(new.type, chosen)}{suffix};"
            )

    for change in diff.added:
        column = change.new
        if column is None:  # pragma: no cover - construction guarantees a new column
            continue
        if include_comments:
            note = "needs a default before backfilling" if not column.nullable else "nullable"
            statements.append(f"-- added {column.name} ({note})")
        statements.append(f"ALTER TABLE {table} ADD COLUMN {column_definition(column, chosen)};")

    for change in diff.removed:
        column = change.old
        if column is None:  # pragma: no cover - construction guarantees an old column
            continue
        if include_comments:
            statements.append(f"-- removed {column.name} (data will be lost)")
        statements.append(f"ALTER TABLE {table} DROP COLUMN {quote_identifier(column.name, chosen)};")

    if rebuild:
        block(
            "sqlite cannot retype a column, so the table is rebuilt",
            *rebuild_statements(diff.right, chosen),
        )

    return statements


def migration_script(
    report: DiffReport,
    *,
    dialect: str = "postgres",
    include_comments: bool = True,
) -> str:
    """A commented, runnable migration script for a whole comparison."""
    chosen = check_dialect(dialect)
    header = [
        f"-- schemadiff migration ({chosen})",
        f"-- from: {report.left_source or 'before'}",
        f"-- to:   {report.right_source or 'after'}",
        f"-- summary: {report.summary()}",
        "",
    ]
    if report.identical:
        return "\n".join(header + ["-- schemas are identical; nothing to migrate"])

    body: list[str] = []
    for table in report.tables:
        if table.status is TableStatus.ADDED:
            if include_comments:
                body.append(f"-- table {table.name} is new")
            if table.table is not None:
                body.append(create_table_statement(table.table, chosen))
            body.append("")
            continue
        if table.status is TableStatus.REMOVED:
            if include_comments:
                body.append(f"-- table {table.name} is gone")
            body.append(drop_table_statement(table.name, chosen))
            body.append("")
            continue
        if table.diff is None:
            continue
        if include_comments:
            body.append(f"-- table {table.name}: {table.diff.summary()}")
        body.extend(alter_statements(table.diff, dialect=chosen, include_comments=include_comments))
        body.append("")
    return "\n".join(header + body).rstrip() + "\n"


@dataclass(frozen=True)
class HeaderMapping:
    """How to rewrite a file header from the left schema to the right one."""

    renames: dict[str, str] = field(default_factory=dict)
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    unchanged: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        """True when the header does not need to change."""
        return not (self.renames or self.added or self.removed)

    def apply_to(self, header: Sequence[str]) -> list[str]:
        """Rewrite ``header``: rename, drop, then append new columns."""
        rewritten: list[str] = []
        for name in header:
            if name in self.removed:
                continue
            rewritten.append(self.renames.get(name, name))
        for name in self.added:
            if name not in rewritten:
                rewritten.append(name)
        return rewritten

    def rows(self) -> list[tuple[str, str, str]]:
        """``(action, before, after)`` rows for the renderer."""
        rows: list[tuple[str, str, str]] = []
        for old, new in sorted(self.renames.items()):
            rows.append(("rename", old, new))
        for name in self.removed:
            rows.append(("drop", name, "—"))
        for name in self.added:
            rows.append(("add", "—", name))
        for name in self.unchanged:
            rows.append(("keep", name, name))
        return rows

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view."""
        return {
            "renames": dict(sorted(self.renames.items())),
            "added": list(self.added),
            "removed": list(self.removed),
            "unchanged": list(self.unchanged),
            "empty": self.empty,
        }


def csv_header_mapping(diff: SchemaDiff) -> HeaderMapping:
    """Header mapping implied by one table's diff."""
    renames: dict[str, str] = {}
    added: list[str] = []
    removed: list[str] = []
    changed_names: set[str] = set()
    for change in diff.changes:
        if change.kind is ChangeKind.RENAMED and change.old and change.new:
            renames[change.old.name] = change.new.name
            changed_names.add(change.old.name)
            changed_names.add(change.new.name)
        elif change.kind is ChangeKind.ADDED and change.new is not None:
            added.append(change.new.name)
            changed_names.add(change.new.name)
        elif change.kind is ChangeKind.REMOVED and change.old is not None:
            removed.append(change.old.name)
            changed_names.add(change.old.name)
        elif change.kind is ChangeKind.RETYPED and change.new is not None:
            changed_names.add(change.new.name)
    unchanged = [
        column.name
        for column in diff.left.columns
        if column.name not in changed_names and diff.right.column(column.name) is not None
    ]
    return HeaderMapping(
        renames=renames,
        added=tuple(added),
        removed=tuple(removed),
        unchanged=tuple(unchanged),
    )


def header_mapping(report: DiffReport) -> HeaderMapping:
    """Header mapping across every compared table (first table wins on clashes)."""
    renames: dict[str, str] = {}
    added: list[str] = []
    removed: list[str] = []
    unchanged: list[str] = []
    for table in report.tables:
        if table.diff is None:
            continue
        mapping = csv_header_mapping(table.diff)
        renames.update(mapping.renames)
        added.extend(mapping.added)
        removed.extend(mapping.removed)
        unchanged.extend(mapping.unchanged)
    return HeaderMapping(
        renames=renames,
        added=tuple(dict.fromkeys(added)),
        removed=tuple(dict.fromkeys(removed)),
        unchanged=tuple(dict.fromkeys(unchanged)),
    )
