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


