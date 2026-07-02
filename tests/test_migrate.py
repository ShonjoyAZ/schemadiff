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


