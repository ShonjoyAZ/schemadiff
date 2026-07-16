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


class TableTests(unittest.TestCase):
    def test_accessors(self) -> None:
        table = customers()
        self.assertEqual(table.names, ("id", "email"))
        self.assertEqual(table.column("email").type, "string")
        self.assertIsNone(table.column("missing"))
        self.assertEqual(table.require("id").name, "id")
        self.assertIn("email", table)
        self.assertNotIn("missing", table)
        self.assertEqual(len(table), 2)
        self.assertEqual(table.types(), {"id": "int", "email": "string"})

    def test_require_unknown_column(self) -> None:
        with self.assertRaises(SchemaError):
            customers().require("missing")

    def test_duplicate_columns_are_rejected(self) -> None:
        with self.assertRaises(SchemaError):
            Table("t", (Column("id", "int"), Column("id", "string")))

    def test_equality_ignores_row_count_source_and_order(self) -> None:
        base = Table("t", (Column("a", "int"), Column("b", "string")))
        reordered = Table(
            "t",
            (Column("b", "string"), Column("a", "int")),
            row_count=99,
            source="other.csv",
            metadata={"kind": "csv"},
        )
        self.assertEqual(base, reordered)
        self.assertEqual(hash(base), hash(reordered))
        self.assertNotEqual(base, Table("t", (Column("a", "int"),)))

    def test_ordering_by_name(self) -> None:
        self.assertLess(Table("a", ()), Table("b", ()))
        self.assertEqual(sorted([Table("b", ()), Table("a", ())])[0].name, "a")

    def test_with_columns_keeps_context(self) -> None:
        table = customers().with_columns((Column("id", "int", nullable=False),))
        self.assertEqual(table.name, "customers")
        self.assertEqual(table.row_count, 3)
        self.assertEqual(len(table), 1)

    def test_negative_counts_rejected(self) -> None:
        with self.assertRaises(SchemaError):
            Table("t", (), row_count=-1)

    def test_to_dict(self) -> None:
        payload = customers().to_dict()
        self.assertEqual(payload["name"], "customers")
        self.assertEqual(payload["row_count"], 3)
        self.assertEqual(payload["columns"][0]["name"], "id")

    def test_new_column_in_place(self) -> None:
        table = customers().with_columns(customers().columns + (Column("age", "int"),))
        self.assertEqual(table.names, ("id", "email", "age"))


class SchemaTests(unittest.TestCase):
    def test_from_table(self) -> None:
        schema = Schema.from_table(customers())
        self.assertEqual(schema.names, ("customers",))
        self.assertEqual(schema.single().name, "customers")
        self.assertEqual(schema.source, "customers.csv")

    def test_single_requires_exactly_one_table(self) -> None:
        with self.assertRaises(SchemaError):
            Schema().single()
        with self.assertRaises(SchemaError):
            Schema((customers(), Table("other", ()))).single()

    def test_lookup(self) -> None:
        schema = Schema((customers(), Table("orders", ())))
        self.assertIsNotNone(schema.table("orders"))
        self.assertIsNone(schema.table("missing"))
        self.assertIn("orders", schema)
        self.assertEqual(len(schema), 2)

    def test_duplicate_tables_rejected(self) -> None:
        with self.assertRaises(SchemaError):
            Schema((customers(), customers()))

    def test_equality_ignores_order_and_source(self) -> None:
        first = Schema((customers(), Table("orders", ())))
        second = Schema((Table("orders", ()), customers()), source="dump.sql")
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))
        self.assertNotEqual(first, Schema((customers(),)))

    def test_to_dict(self) -> None:
        payload = Schema((customers(),), source="dump.sql").to_dict()
        self.assertEqual(payload["source"], "dump.sql")
        self.assertEqual(payload["tables"][0]["name"], "customers")

    def test_str(self) -> None:
        self.assertEqual(str(Schema((customers(),))), "Schema(customers)")
        self.assertEqual(str(customers()), "customers(id, email)")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
