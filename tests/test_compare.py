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


class RenameTests(unittest.TestCase):
    def test_obvious_rename_is_detected(self) -> None:
        left = table("t", column("cust_id", "int", False))
        right = table("t", column("customer_id", "int", False))
        diff = diff_tables(left, right)
        self.assertEqual(len(diff.changes), 1)
        change = diff.changes[0]
        self.assertIs(change.kind, ChangeKind.RENAMED)
        self.assertEqual((change.old.name, change.new.name), ("cust_id", "customer_id"))
        self.assertGreater(change.similarity, 0.4)
        self.assertFalse(change.retyped)

    def test_rename_with_type_change(self) -> None:
        left = table("t", column("cust_id", "int", False))
        right = table("t", column("customer_id", "float", False))
        change = diff_tables(left, right).changes[0]
        self.assertIs(change.kind, ChangeKind.RENAMED)
        self.assertTrue(change.retyped)
        self.assertIn("integers", change.note)

    def test_unrelated_names_are_not_paired(self) -> None:
        left = table("t", column("fax"))
        right = table("t", column("loyalty_tier"))
        diff = diff_tables(left, right)
        self.assertEqual([c.kind for c in diff.changes], [ChangeKind.ADDED, ChangeKind.REMOVED])
        self.assertEqual(diff.renamed, ())

    def test_threshold_controls_detection(self) -> None:
        left = table("t", column("cust_id", "int"))
        right = table("t", column("customer_id", "int"))
        self.assertEqual(len(diff_tables(left, right, rename_threshold=0.99).renamed), 0)
        self.assertEqual(len(diff_tables(left, right, rename_threshold=0.55).renamed), 1)

    def test_renames_can_be_disabled(self) -> None:
        left = table("t", column("cust_id", "int"))
        right = table("t", column("customer_id", "int"))
        diff = diff_tables(left, right, detect_renames=False)
        self.assertEqual(len(diff.renamed), 0)
        self.assertEqual((len(diff.added), len(diff.removed)), (1, 1))

    def test_greedy_pairing_is_deterministic(self) -> None:
        left = table("t", column("user_id", "int"), column("user", "int"))
        right = table("t", column("userid", "int"))
        first = diff_tables(left, right)
        second = diff_tables(left, right)
        self.assertEqual(
            [(c.kind, c.name) for c in first.changes],
            [(c.kind, c.name) for c in second.changes],
        )
        self.assertEqual(len(first.renamed), 1)

    def test_pair_score_is_symmetric_and_bounded(self) -> None:
        left = column("user", "int")
        right = column("user_id", "float")
        forward, similarity = pair_score(left, right)
        backward, _ = pair_score(right, left)
        self.assertAlmostEqual(forward, backward)
        self.assertGreaterEqual(similarity, 0.0)
        self.assertLessEqual(forward, 1.0)


class OrderingTests(unittest.TestCase):
    def test_column_order_does_not_matter(self) -> None:
        columns = [column("a", "int"), column("b"), column("cust_id", "int")]
        new_columns = [column("b"), column("customer_id", "int"), column("a", "float")]
        first = diff_tables(table("t", *columns), table("t", *new_columns))
        second = diff_tables(table("t", *reversed(columns)), table("t", *reversed(new_columns)))
        self.assertEqual(
            [(c.kind, c.name) for c in first.changes],
            [(c.kind, c.name) for c in second.changes],
        )

    def test_presentation_order(self) -> None:
        left = table("t", column("old_name", "int"), column("tally", "int"), column("dropped"))
        right = table("t", column("new_name", "int"), column("tally", "float"), column("fresh"))
        kinds = [c.kind for c in diff_tables(left, right, rename_threshold=0.4).changes]
        self.assertEqual(
            kinds,
            [ChangeKind.RENAMED, ChangeKind.RETYPED, ChangeKind.ADDED, ChangeKind.REMOVED],
        )


