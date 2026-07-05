"""The schema model: :class:`Column`, :class:`Table` and :class:`Schema`.

The dataclasses are frozen, comparable and hashable.  Equality looks at what a
schema *means* — names, types and nullability — and deliberately ignores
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


