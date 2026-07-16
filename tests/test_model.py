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


class ColumnTests(unittest.TestCase):
    def test_names_and_types_are_normalised(self) -> None:
        column = Column("  Email ", " STRING ")
        self.assertEqual(column.name, "Email")
        self.assertEqual(column.type, "string")

    def test_definition(self) -> None:
        self.assertEqual(Column("id", "int", nullable=False).definition, "id int NOT NULL")
        self.assertEqual(Column("id", "int").definition, "id int")

    def test_rejects_empty_name_and_type(self) -> None:
        with self.assertRaises(SchemaError):
            Column("   ")
        with self.assertRaises(SchemaError):
            Column("id", "  ")

    def test_equality_ignores_metadata(self) -> None:
        plain = Column("id", "int", nullable=False)
        documented = Column("id", "int", nullable=False, metadata={"sql_type": "SERIAL"})
        self.assertEqual(plain, documented)
        self.assertEqual(hash(plain), hash(documented))
        self.assertNotEqual(plain, Column("id", "int", nullable=True))
        self.assertNotEqual(plain, Column("other", "int", nullable=False))

    def test_ordering_and_hashing(self) -> None:
        columns = [Column("b", "int"), Column("a", "string"), Column("a", "int")]
        self.assertEqual([c.name for c in sorted(columns)], ["a", "a", "b"])
        self.assertEqual(len({Column("a", "int"), Column("a", "int")}), 1)

    def test_to_dict(self) -> None:
        self.assertEqual(
            Column("id", "int", nullable=False).to_dict(),
            {"name": "id", "type": "int", "nullable": False},
        )


