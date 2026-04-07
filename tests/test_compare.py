"""Tests for ``schemadiff.compare``: change classes and rename detection."""

from __future__ import annotations

import json
import unittest

from schemadiff.compare import (
    ChangeKind,
    ColumnChange,
    TableStatus,
    diff_schemas,
    diff_tables,
    pair_score,
)
from schemadiff.errors import CompareError
from schemadiff.model import Column, Schema, Table

from .support import load


def column(name: str, type_name: str = "string", nullable: bool = True) -> Column:
    return Column(name, type_name, nullable=nullable)


def table(name: str, *columns: Column) -> Table:
    return Table(name, columns)


class BasicDiffTests(unittest.TestCase):
    def test_identical(self) -> None:
        left = table("t", column("id", "int", False), column("email"))
        right = table("t", column("email"), column("id", "int", False))
        diff = diff_tables(left, right)
        self.assertTrue(diff.identical)
        self.assertEqual(diff.changes, ())
        self.assertEqual(diff.exit_code, 0)
        self.assertEqual(diff.summary(), "identical")

    def test_added_and_removed(self) -> None:
        left = table("t", column("id", "int", False), column("fax"))
        right = table("t", column("id", "int", False), column("phone"))
        diff = diff_tables(left, right)
        self.assertEqual([c.kind for c in diff.changes], [ChangeKind.ADDED, ChangeKind.REMOVED])
        self.assertEqual(diff.added[0].name, "phone")
        self.assertEqual(diff.removed[0].name, "fax")
        self.assertFalse(diff.identical)
        self.assertEqual(diff.exit_code, 1)

    def test_retyped(self) -> None:
        left = table("t", column("age", "int"))
        right = table("t", column("age", "float"))
        diff = diff_tables(left, right)
        change = diff.changes[0]
        self.assertIs(change.kind, ChangeKind.RETYPED)
        self.assertEqual(change.name, "age")
        self.assertIn("integers", change.note)
        self.assertFalse(change.retyped)  # not a rename
        self.assertEqual(change.description, "int → float")

    def test_nullability_change_is_reported(self) -> None:
        left = table("t", column("email", "string", nullable=True))
        right = table("t", column("email", "string", nullable=False))
        change = diff_tables(left, right).changes[0]
        self.assertIs(change.kind, ChangeKind.RETYPED)
        self.assertIn("nullable → NOT NULL", change.note)
        reverse = diff_tables(right, left).changes[0]
        self.assertIn("NOT NULL → nullable", reverse.note)

    def test_counts_and_summary(self) -> None:
        left = table("t", column("a", "int"), column("b", "int"), column("gone"))
        right = table("t", column("a", "float"), column("b", "int"), column("c", "int"))
        diff = diff_tables(left, right)
        self.assertEqual(diff.counts(), {"added": 1, "removed": 1, "retyped": 1, "renamed": 0})
        self.assertEqual(diff.summary(), "1 added, 1 removed, 1 retyped")

    def test_change_for(self) -> None:
        left = table("t", column("a", "int"))
        right = table("t", column("a", "float"), column("b"))
        diff = diff_tables(left, right)
        self.assertIsNotNone(diff.change_for("a"))
        self.assertIsNotNone(diff.change_for("b"))
        self.assertIsNone(diff.change_for("zzz"))


