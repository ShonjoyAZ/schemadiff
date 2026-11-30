"""Tests for ``schemadiff.migrate``: SQL suggestions and header mapping."""

from __future__ import annotations

import unittest

from schemadiff.compare import diff_schemas, diff_tables
from schemadiff.errors import MigrationError
from schemadiff.migrate import (
    DIALECTS,
    HeaderMapping,
    alter_statements,
    check_dialect,
    column_definition,
    create_table_statement,
    csv_header_mapping,
    drop_table_statement,
    header_mapping,
    migration_script,
    quote_identifier,
    rebuild_statements,
    sql_type,
)
from schemadiff.model import Column, Schema, Table

from .support import load


def column(name: str, type_name: str = "string", nullable: bool = True) -> Column:
    return Column(name, type_name, nullable=nullable)


def table(name: str, *columns: Column) -> Table:
    return Table(name, columns)


def sample_diff():
    left = table(
        "customers",
        column("id", "int", False),
        column("email", "string", False),
        column("total", "int", False),
        column("notes"),
    )
    right = table(
        "customers",
        column("id", "int", False),
        column("email_address", "string", False),
        column("total", "float", False),
        column("status", "string", False),
        column("created", "date"),
    )
    return diff_tables(left, right)


class DialectTests(unittest.TestCase):
    def test_check_dialect(self) -> None:
        self.assertEqual(check_dialect("POSTGRES"), "postgres")
        self.assertEqual(set(DIALECTS), {"postgres", "mysql", "sqlite"})
        with self.assertRaises(MigrationError):
            check_dialect("oracle")

    def test_sql_types(self) -> None:
        self.assertEqual(sql_type("int", "postgres"), "INTEGER")
        self.assertEqual(sql_type("datetime", "mysql"), "DATETIME")
        self.assertEqual(sql_type("json", "postgres"), "JSONB")
        self.assertEqual(sql_type("bool", "sqlite"), "INTEGER")
        with self.assertRaises(MigrationError):
            sql_type("geometry", "postgres")

    def test_quoting(self) -> None:
        self.assertEqual(quote_identifier("orders", "postgres"), '"orders"')
        self.assertEqual(quote_identifier("orders", "mysql"), "`orders`")
        self.assertEqual(quote_identifier('we"ird', "postgres"), '"we""ird"')
        self.assertEqual(quote_identifier("we`ird", "mysql"), "`we``ird`")
        with self.assertRaises(MigrationError):
            quote_identifier("x", "oracle")

    def test_column_definition(self) -> None:
        self.assertEqual(column_definition(column("id", "int", False), "postgres"), '"id" INTEGER NOT NULL')
        self.assertEqual(column_definition(column("id", "int"), "mysql"), "`id` INT")

    def test_table_statements(self) -> None:
        created = create_table_statement(table("t", column("id", "int", False)), "postgres")
        self.assertIn('CREATE TABLE "t" (', created)
        self.assertIn('"id" INTEGER NOT NULL', created)
        self.assertTrue(created.endswith(");"))
        self.assertEqual(drop_table_statement("t", "mysql"), "DROP TABLE `t`;")

    def test_rebuild_requires_sqlite(self) -> None:
        with self.assertRaises(MigrationError):
            rebuild_statements(table("t", column("id", "int")), "postgres")


class AlterStatementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.diff = sample_diff()

    def test_postgres(self) -> None:
        statements = alter_statements(self.diff, dialect="postgres")
        joined = "\n".join(statements)
        self.assertIn('RENAME COLUMN "email" TO "email_address"', joined)
        self.assertIn('ALTER COLUMN "total" TYPE DOUBLE PRECISION USING "total"::DOUBLE PRECISION', joined)
        self.assertIn('ADD COLUMN "status" TEXT NOT NULL', joined)
        self.assertIn('ADD COLUMN "created" DATE', joined)
        self.assertIn('DROP COLUMN "notes"', joined)
        self.assertNotIn("MODIFY COLUMN", joined)

    def test_mysql(self) -> None:
        joined = "\n".join(alter_statements(self.diff, dialect="mysql"))
        self.assertIn("RENAME COLUMN `email` TO `email_address`", joined)
        self.assertIn("MODIFY COLUMN `total` DOUBLE", joined)
        self.assertIn("ADD COLUMN `status` TEXT NOT NULL", joined)
        self.assertNotIn("USING", joined)

    def test_sqlite_rebuilds_once(self) -> None:
        statements = alter_statements(self.diff, dialect="sqlite")
        joined = "\n".join(statements)
        self.assertEqual(joined.count("RENAME TO"), 1)
        self.assertEqual(joined.count("CREATE TABLE"), 1)
        self.assertIn("INSERT INTO", joined)
        self.assertNotIn("ALTER COLUMN", joined)

    def test_comments_are_optional(self) -> None:
        with_comments = alter_statements(self.diff, include_comments=True)
        self.assertTrue(any(statement.startswith("--") for statement in with_comments))
        without = alter_statements(self.diff)
        self.assertFalse(any(statement.startswith("--") for statement in without))

    def test_rename_with_retype_emits_both(self) -> None:
        diff = diff_tables(
            table("t", column("cust_id", "int", False)),
            table("t", column("customer_id", "float", False)),
        )
        statements = alter_statements(diff, dialect="postgres", include_comments=True)
        self.assertTrue(any("RENAME COLUMN" in statement for statement in statements))
        self.assertTrue(any("ALTER COLUMN" in statement and "TYPE" in statement for statement in statements))
        self.assertTrue(any("also retyped" in statement for statement in statements))

    def test_nullability_only_change(self) -> None:
        diff = diff_tables(
            table("t", column("email", "string", True)),
            table("t", column("email", "string", False)),
        )
        postgres = alter_statements(diff, dialect="postgres")
        self.assertEqual(len(postgres), 1)
        self.assertIn("SET NOT NULL", postgres[0])
        mysql = alter_statements(diff, dialect="mysql")
        self.assertIn("MODIFY COLUMN `email` TEXT NOT NULL", mysql[0])

    def test_identical_diff_has_no_statements(self) -> None:
        diff = diff_tables(table("t", column("id", "int")), table("t", column("id", "int")))
        self.assertEqual(alter_statements(diff), [])


class ScriptTests(unittest.TestCase):
    def test_identical_report(self) -> None:
        report = diff_schemas(
            Schema.from_table(table("t", column("id", "int"))),
            Schema.from_table(table("t", column("id", "int"))),
        )
        script = migration_script(report)
        self.assertIn("nothing to migrate", script)
        self.assertIn("-- schemadiff migration (postgres)", script)

    def test_added_and_removed_tables(self) -> None:
        left = Schema((table("a", column("id", "int")), table("gone", column("id", "int"))))
        right = Schema((table("a", column("id", "int")), table("fresh", column("id", "int"))))
        script = migration_script(diff_schemas(left, right), dialect="postgres")
        self.assertIn('CREATE TABLE "fresh"', script)
        self.assertIn('DROP TABLE "gone";', script)
        self.assertIn("is new", script)
        self.assertIn("is gone", script)

    def test_dialect_and_sources_in_header(self) -> None:
        report = diff_schemas(load("orders_before.csv"), load("orders_after.csv"))
        script = migration_script(report, dialect="mysql")
        self.assertIn("(mysql)", script)
        self.assertIn("orders_before.csv", script)
        self.assertIn("orders_after.csv", script)
        self.assertIn("ALTER TABLE `orders_after`", script)

    def test_unknown_dialect(self) -> None:
        report = diff_schemas(load("orders_before.csv"), load("orders_after.csv"))
        with self.assertRaises(MigrationError):
            migration_script(report, dialect="oracle")


class HeaderMappingTests(unittest.TestCase):
    def test_fixture_mapping(self) -> None:
        report = diff_schemas(load("customers_before.csv"), load("customers_after.csv"))
        mapping = header_mapping(report)
        self.assertEqual(mapping.renames, {"email": "email_address"})
        self.assertEqual(mapping.added, ("loyalty_tier",))
        self.assertEqual(mapping.removed, ("fax",))
        self.assertIn("full_name", mapping.unchanged)
        self.assertNotIn("age", mapping.unchanged)  # retyped
        self.assertFalse(mapping.empty)

    def test_apply_to_header(self) -> None:
        mapping = HeaderMapping(
            renames={"email": "email_address"},
            added=("loyalty_tier",),
            removed=("fax",),
        )
        self.assertEqual(
            mapping.apply_to(["id", "email", "fax"]),
            ["id", "email_address", "loyalty_tier"],
        )
        self.assertEqual(mapping.apply_to(["id", "loyalty_tier"]), ["id", "loyalty_tier"])

    def test_rows_and_empty(self) -> None:
        mapping = HeaderMapping(renames={"a": "b"}, added=("c",), removed=("d",), unchanged=("e",))
        self.assertEqual(
            mapping.rows(),
            [("rename", "a", "b"), ("drop", "d", "-"), ("add", "-", "c"), ("keep", "e", "e")],
        )
        self.assertTrue(HeaderMapping().empty)
        self.assertEqual(HeaderMapping().apply_to(["x"]), ["x"])

    def test_to_dict(self) -> None:
        payload = HeaderMapping(renames={"a": "b"}, added=("c",)).to_dict()
        self.assertEqual(payload["renames"], {"a": "b"})
        self.assertEqual(payload["added"], ["c"])
        self.assertFalse(payload["empty"])

    def test_single_diff_mapping(self) -> None:
        diff = diff_tables(
            table("t", column("id", "int"), column("note")),
            table("t", column("id", "int"), column("notes")),
        )
        mapping = csv_header_mapping(diff)
        self.assertEqual(mapping.renames, {"note": "notes"})
        self.assertEqual(mapping.unchanged, ("id",))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
