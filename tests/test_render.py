"""Tests for ``schemadiff.render``: tables, tiers, JSON and Markdown."""

from __future__ import annotations

import json
import unittest

from schemadiff.compare import ChangeKind, diff_schemas
from schemadiff.migrate import HeaderMapping
from schemadiff.model import Column, Schema, Table
from schemadiff.render import (
    EXIT_DIFFERENCES,
    EXIT_ERROR,
    EXIT_IDENTICAL,
    Style,
    change_rows,
    exit_label,
    heading,
    markdown_rows,
    pad,
    render_diff,
    render_headers,
    render_inferred,
    render_json,
    render_markdown,
    render_report,
    render_type_lattice,
    resolve_width,
    strip_ansi,
    summary_line,
    table,
    truncate,
    visible_width,
)

from .support import load


def report():
    return diff_schemas(load("orders_before.csv"), load("orders_after.csv"))


def customers_report():
    return diff_schemas(load("customers_before.csv"), load("customers_after.csv"))


class TextHelperTests(unittest.TestCase):
    def test_strip_and_width(self) -> None:
        painted = "\x1b[31mERROR\x1b[0m"
        self.assertEqual(strip_ansi(painted), "ERROR")
        self.assertEqual(visible_width(painted), 5)

    def test_truncate(self) -> None:
        self.assertEqual(truncate("abcdef", 4), "abc…")
        self.assertEqual(truncate("abc", 10), "abc")
        self.assertEqual(truncate("abc", 0), "")
        self.assertEqual(truncate("abc", 1), "…")
        self.assertEqual(truncate("\x1b[32mabcdef\x1b[0m", 4), "abc…")

    def test_pad(self) -> None:
        self.assertEqual(pad("ab", 4), "ab  ")
        self.assertEqual(pad("ab", 4, right=True), "  ab")

    def test_resolve_width(self) -> None:
        self.assertEqual(resolve_width(80), 80)
        self.assertEqual(resolve_width(1), 32)
        self.assertEqual(resolve_width(10_000), 200)
        self.assertEqual(resolve_width(None, default=90), 90)


class StyleTests(unittest.TestCase):
    def test_disabled_is_plain(self) -> None:
        style = Style(False)
        for method in (style.bold, style.dim, style.good, style.bad, style.warn):
            self.assertEqual(method("x"), "x")
        self.assertEqual(style.kind("added", "x"), "x")

    def test_enabled_wraps_but_strips_clean(self) -> None:
        style = Style(True)
        painted = style.kind(ChangeKind.RENAMED, "→ renamed")
        self.assertTrue(painted.startswith("\x1b["))
        self.assertEqual(strip_ansi(painted), "→ renamed")
        self.assertEqual(strip_ansi(style.kind("removed")), "removed")


class TableTests(unittest.TestCase):
    def test_alignment_and_width(self) -> None:
        rendered = table(["Name", "Count"], [["alpha", "1"], ["b", "22"]], width=40)
        lines = rendered.splitlines()
        self.assertEqual(lines[0], "Name   Count")
        self.assertTrue(lines[1].startswith("─────"))
        self.assertEqual(lines[2], "alpha  1")
        self.assertLessEqual(max(len(line) for line in lines), 40)

    def test_right_alignment(self) -> None:
        rendered = table(["n", "label"], [["7", "x"], ["12", "y"]], width=30, align_right={0})
        lines = rendered.splitlines()
        self.assertEqual(lines[0], " n  label")
        self.assertEqual(lines[2], " 7  x")
        self.assertEqual(lines[3], "12  y")

    def test_narrow_width_truncates(self) -> None:
        rendered = table(["A", "B"], [["x" * 40, "y" * 40]], width=30)
        for line in rendered.splitlines():
            self.assertLessEqual(len(line), 30)

    def test_heading(self) -> None:
        rendered = heading("table t", width=20, style=Style(False))
        self.assertIn("table t", rendered)
        self.assertEqual(len(rendered), 20)


class DiffRowsTests(unittest.TestCase):
    def test_tiers(self) -> None:
        diff = customers_report().tables[0].diff
        wide_headers, wide_rows = change_rows(diff, width=100)
        self.assertIn("Note", wide_headers)
        self.assertEqual(len(wide_rows), 5)

        medium_headers, _ = change_rows(diff, width=80)
        self.assertNotIn("Note", medium_headers)
        self.assertIn("Before", medium_headers)

        narrow_headers, narrow_rows = change_rows(diff, width=40)
        self.assertEqual(narrow_headers, ["Change", "Column", "Detail"])
        self.assertIn("→", narrow_rows[0][2])

    def test_summary_line(self) -> None:
        self.assertEqual(summary_line(customers_report().tables[0].diff), "1 added, 1 removed, 2 retyped, 1 renamed")

    def test_identical_diff_rows(self) -> None:
        left = Schema.from_table(Table("t", (Column("id", "int"),)))
        report_identical = diff_schemas(left, left)
        headers, rows = change_rows(report_identical.tables[0].diff)
        self.assertTrue(headers)
        self.assertEqual(rows, [])


class DiffRenderTests(unittest.TestCase):
    def test_render_diff(self) -> None:
        diff = report().tables[0].diff
        rendered = render_diff(diff, width=100)
        self.assertIn("orders_before → orders_after", rendered)
        self.assertIn("renamed", rendered)
        self.assertIn("cust_id", rendered)
        self.assertNotIn("\x1b[", rendered)

    def test_identits_message(self) -> None:
        left = Schema.from_table(Table("t", (Column("id", "int"),)))
        diff = diff_schemas(left, left).tables[0].diff
        self.assertIn("identical", render_diff(diff))

    def test_report_with_added_and_removed_tables(self) -> None:
        left = Schema((Table("kept", (Column("id", "int"),)), Table("gone", (Column("id", "int"),))))
        right = Schema((Table("kept", (Column("id", "float"),)), Table("fresh", (Column("id", "int"),))))
        rendered = render_report(diff_schemas(left, right), width=100)
        self.assertIn("table fresh added", rendered)
        self.assertIn("table gone removed", rendered)
        self.assertIn("table kept", rendered)
        self.assertIn("exit code 1", rendered)

    def test_report_identical_footer(self) -> None:
        table_one = Table("t", (Column("id", "int"),))
        rendered = render_report(diff_schemas(Schema.from_table(table_one), Schema.from_table(table_one)))
        self.assertIn("schemas are identical", rendered)
        self.assertNotIn("exit code", rendered)

    def test_json(self) -> None:
        payload = json.loads(render_json(report()))
        self.assertEqual(payload["exit_code"], 1)
        self.assertEqual(payload["counts"]["renamed"], 1)

    def test_markdown(self) -> None:
        text = render_markdown(report())
        self.assertTrue(text.startswith("# Schema diff"))
        self.assertIn("## `orders_after`", text)
        self.assertIn("| → renamed | `cust_id` |", text)
        self.assertIn("**Summary:**", text)
        self.assertIn("**From:**", text)

    def test_markdown_rows_plain_text(self) -> None:
        rows = markdown_rows(report().tables[0].diff)
        self.assertEqual(rows[0], "| Change | Column | Before | After | Note |")
        self.assertTrue(any(row.startswith("| + added |") for row in rows))

    def test_markdown_for_table_changes(self) -> None:
        kept = Table("kept", (Column("id", "int"),))
        left = Schema((Table("gone", (Column("id", "int"),)), kept))
        right = Schema((Table("fresh", (Column("id", "int"),)), kept))
        text = render_markdown(diff_schemas(left, right))
        self.assertIn("## `fresh` — table added", text)
        self.assertIn("## `gone` — table removed", text)

    def test_infer_rendering(self) -> None:
        schema = load("warehouse_before.sql")
        rendered = render_inferred(schema.table("orders"), width=100)
        self.assertIn("declared NUMERIC(10, 2)", rendered)
        self.assertIn("declared schema", rendered)

    def test_infer_rendering_for_csv(self) -> None:
        rendered = render_inferred(load("customers_after.csv").single(), width=60)
        self.assertIn("rows sampled", rendered)
        self.assertIn("loyalty_tier", rendered)

    def test_headers_rendering(self) -> None:
        mapping = HeaderMapping(renames={"email": "email_address"}, added=("tier",), removed=("fax",))
        rendered = render_headers(mapping, width=80)
        self.assertIn("rename", rendered)
        self.assertIn("email_address", rendered)
        self.assertIn("header is unchanged", render_headers(HeaderMapping()))

    def test_type_lattice(self) -> None:
        from schemadiff.infer import type_table

        rendered = render_type_lattice(type_table(), width=90)
        self.assertIn("datetime", rendered)
        self.assertIn("Widens to", rendered)

    def test_exit_labels(self) -> None:
        self.assertEqual(exit_label(EXIT_IDENTICAL), "identical")
        self.assertEqual(exit_label(EXIT_DIFFERENCES), "differences found")
        self.assertEqual(exit_label(EXIT_ERROR), "error")
        self.assertEqual(exit_label(99), "unknown")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
