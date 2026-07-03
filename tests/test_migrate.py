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


