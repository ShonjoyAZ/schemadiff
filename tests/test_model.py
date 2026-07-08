"""Tests for ``schemadiff.model``: columns, tables, schemas and equality."""

from __future__ import annotations

import unittest

from schemadiff.errors import SchemaError
from schemadiff.model import Column, Schema, Table


def customers() -> Table:
    return Table(
        "customers",
        (
            Column("id", "int", nullable=False),
            Column("email", "string", nullable=False),
        ),
        row_count=3,
        source="customers.csv",
    )


