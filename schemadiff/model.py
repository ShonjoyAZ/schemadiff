"""The schema model: :class:`Column`, :class:`Table` and :class:`Schema`.

The dataclasses are frozen, comparable and hashable.  Equality looks at what a
schema *means* - names, types and nullability - and deliberately ignores
metadata such as the source path, the sampled row count or where a column sat in
a file.  That is what makes two files comparable at all::

    >>> Column("id", "int") == Column("id", "int", metadata={"source": "csv"})
    True

Ordering is by name, so sorting a schema is stable no matter how the columns
were read.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .errors import SchemaError


@dataclass(frozen=True, eq=False)
class Column:
    """One column: a name, a canonical type and a nullability flag."""

    name: str
    type: str = "string"
    nullable: bool = True
    metadata: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        name = self.name.strip() if isinstance(self.name, str) else ""
        if not name:
            raise SchemaError("a column needs a non-empty name")
        if not isinstance(self.type, str) or not self.type.strip():
            raise SchemaError(f"column {name!r} needs a type")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "type", self.type.strip().lower())

    @property
    def key(self) -> tuple[str, str, bool]:
        """Comparison key: ``(name, type, nullable)``."""
        return (self.name, self.type, self.nullable)

    @property
    def definition(self) -> str:
        """SQL-ish rendering, e.g. ``id int NOT NULL``."""
        return f"{self.name} {self.type}" + ("" if self.nullable else " NOT NULL")

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view."""
        return {"name": self.name, "type": self.type, "nullable": self.nullable}

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Column):
            return NotImplemented
        return self.key == other.key

    def __lt__(self, other: Column) -> bool:
        if not isinstance(other, Column):  # pragma: no cover - defensive
            return NotImplemented
        return self.key < other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __str__(self) -> str:
        return self.definition


@dataclass(frozen=True, eq=False)
class Table:
    """An ordered collection of columns with a name."""

    name: str = "table"
    columns: Sequence[Column] = ()
    row_count: int | None = None
    sample_size: int | None = None
    source: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        name = self.name.strip() if isinstance(self.name, str) else ""
        if not name:
            raise SchemaError("a table needs a non-empty name")
        columns = tuple(self.columns)
        seen: set[str] = set()
        duplicates: list[str] = []
        for column in columns:
            if not isinstance(column, Column):
                raise SchemaError(f"table {name!r} contains something that is not a Column")
            if column.name in seen:
                duplicates.append(column.name)
            seen.add(column.name)
        if duplicates:
            raise SchemaError(f"table {name!r} has duplicate column(s): {', '.join(sorted(duplicates))}")
        for attribute in ("row_count", "sample_size"):
            value = getattr(self, attribute)
            if value is not None and value < 0:
                raise SchemaError(f"table {name!r}: {attribute} cannot be negative")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "columns", columns)

    @property
    def names(self) -> tuple[str, ...]:
        """Column names in declaration order."""
        return tuple(column.name for column in self.columns)

    @property
    def hash_key(self) -> tuple[str, tuple[tuple[str, str, bool], ...]]:
        """Stable hash input: the table name and its sorted column keys."""
        return (self.name, tuple(sorted(column.key for column in self.columns)))

    @property
    def sorted_columns(self) -> tuple[Column, ...]:
        """Columns ordered by name."""
        return tuple(sorted(self.columns))

    def column(self, name: str) -> Column | None:
        """Column called ``name``, or ``None``."""
        for column in self.columns:
            if column.name == name:
                return column
        return None

    def require(self, name: str) -> Column:
        """Column called ``name``.

        Raises:
            SchemaError: when the column does not exist.
        """
        found = self.column(name)
        if found is None:
            raise SchemaError(f"table {self.name!r} has no column {name!r}")
        return found

    def types(self) -> dict[str, str]:
        """Mapping of column name to canonical type."""
        return {column.name: column.type for column in self.columns}

    def with_columns(self, columns: Sequence[Column]) -> Table:
        """Copy of this table with different columns."""
        return Table(
            name=self.name,
            columns=columns,
            row_count=self.row_count,
            sample_size=self.sample_size,
            source=self.source,
            metadata=self.metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view."""
        return {
            "name": self.name,
            "columns": [column.to_dict() for column in self.columns],
            "row_count": self.row_count,
            "sample_size": self.sample_size,
            "source": self.source,
        }

    def __len__(self) -> int:
        return len(self.columns)

    def __iter__(self) -> Iterator[Column]:
        return iter(self.columns)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self.column(name) is not None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Table):
            return NotImplemented
        return self.name == other.name and {c.name: c for c in self.columns} == {
            c.name: c for c in other.columns
        }

    def __lt__(self, other: Table) -> bool:
        if not isinstance(other, Table):  # pragma: no cover - defensive
            return NotImplemented
        return self.name < other.name

    def __hash__(self) -> int:
        return hash(self.hash_key)

    def __str__(self) -> str:
        return f"{self.name}({', '.join(column.name for column in self.columns)})"


@dataclass(frozen=True, eq=False)
class Schema:
    """A named collection of tables, e.g. everything in one DDL file."""

    tables: Sequence[Table] = ()
    source: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        tables = tuple(self.tables)
        seen: set[str] = set()
        duplicates: list[str] = []
        for table in tables:
            if not isinstance(table, Table):
                raise SchemaError("a schema contains something that is not a Table")
            if table.name in seen:
                duplicates.append(table.name)
            seen.add(table.name)
        if duplicates:
            raise SchemaError(f"duplicate table(s): {', '.join(sorted(duplicates))}")
        object.__setattr__(self, "tables", tables)

    @classmethod
    def from_table(cls, table: Table, *, source: str | None = None) -> Schema:
        """Wrap a single table in a schema."""
        return cls(tables=(table,), source=source or table.source)

    @property
    def names(self) -> tuple[str, ...]:
        """Table names in declaration order."""
        return tuple(table.name for table in self.tables)

    def table(self, name: str) -> Table | None:
        """Table called ``name``, or ``None``."""
        for table in self.tables:
            if table.name == name:
                return table
        return None

    def single(self) -> Table:
        """The only table in the schema.

        Raises:
            SchemaError: when the schema does not hold exactly one table.
        """
        if len(self.tables) != 1:
            raise SchemaError(
                f"expected exactly one table, found {len(self.tables)}: {', '.join(self.names)}"
            )
        return self.tables[0]

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready view."""
        return {
            "source": self.source,
            "tables": [table.to_dict() for table in self.tables],
        }

    def __len__(self) -> int:
        return len(self.tables)

    def __iter__(self) -> Iterator[Table]:
        return iter(self.tables)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self.table(name) is not None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Schema):
            return NotImplemented
        return {table.name: table for table in self.tables} == {
            table.name: table for table in other.tables
        }

    def __lt__(self, other: Schema) -> bool:
        if not isinstance(other, Schema):  # pragma: no cover - defensive
            return NotImplemented
        return self.names < other.names

    def __hash__(self) -> int:
        return hash(tuple(sorted(table.hash_key for table in self.tables)))

    def __str__(self) -> str:
        return f"Schema({', '.join(self.names)})"
