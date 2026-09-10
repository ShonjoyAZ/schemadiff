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


