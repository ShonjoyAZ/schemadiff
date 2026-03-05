"""End-to-end tests for the ``schemadiff`` command line."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from schemadiff import __version__

from .support import fixture, run_cli

CUSTOMERS = (fixture("customers_before.csv"), fixture("customers_after.csv"))
ORDERS = (fixture("orders_before.csv"), fixture("orders_after.csv"))
WAREHOUSE = (fixture("warehouse_before.sql"), fixture("warehouse_after.sql"))


class CompareTests(unittest.TestCase):
    def test_csv_diff(self) -> None:
        code, out, err = run_cli(["compare", *CUSTOMERS, "--no-color"])
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        self.assertIn("renamed", out)
        self.assertIn("email_address", out)
        self.assertIn("loyalty_tier", out)
        self.assertIn("exit code 1", out)
        self.assertNotIn("\x1b[", out)

    def test_identical_files(self) -> None:
        code, out, _ = run_cli(["compare", CUSTOMERS[0], CUSTOMERS[0], "--no-color"])
        self.assertEqual(code, 0)
        self.assertIn("identical", out)

    def test_json_output(self) -> None:
        code, out, _ = run_cli(["compare", *ORDERS, "--json"])
        payload = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(payload["exit_code"], 1)
        self.assertEqual(payload["counts"], {"added": 1, "removed": 1, "retyped": 0, "renamed": 1})
        self.assertEqual(payload["tables"][0]["status"], "compared")

    def test_markdown_output(self) -> None:
        code, out, _ = run_cli(["compare", *ORDERS, "--markdown"])
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("# Schema diff"))
        self.assertIn("| → renamed |", out)

    def test_renames_can_be_disabled(self) -> None:
        code, out, _ = run_cli(["compare", *CUSTOMERS, "--json", "--no-renames"])
        payload = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(payload["counts"]["renamed"], 0)
        self.assertEqual(payload["counts"]["added"], 2)
        self.assertEqual(payload["counts"]["removed"], 2)

    def test_high_threshold_suppresses_renames(self) -> None:
        code, out, _ = run_cli(["compare", *CUSTOMERS, "--json", "--rename-threshold", "0.99"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["counts"]["renamed"], 0)

    def test_sql_multi_table(self) -> None:
        code, out, _ = run_cli(["compare", *WAREHOUSE, "--no-color", "--width", "100"])
        self.assertEqual(code, 1)
        self.assertIn("table customers", out)
        self.assertIn("table orders", out)
        self.assertIn("customer_id", out)

    def test_jsonl_diff(self) -> None:
        code, out, _ = run_cli(
            ["compare", fixture("events_before.jsonl"), fixture("events_after.jsonl"), "--json"]
        )
        payload = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(payload["counts"]["renamed"], 1)
        self.assertEqual(payload["tables"][0]["changes"][0]["column"], "user_id")

    def test_missing_file(self) -> None:
        code, out, err = run_cli(["compare", "/nope/a.csv", CUSTOMERS[1]])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("cannot read", err)

    def test_unsupported_extension(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "schema.txt"
            path.write_text("id,name\n1,a\n", encoding="utf-8")
            code, _, err = run_cli(["compare", str(path), CUSTOMERS[1]])
        self.assertEqual(code, 2)
        self.assertIn("cannot detect a schema format", err)

    def test_invalid_threshold(self) -> None:
        code, _, err = run_cli(["compare", *ORDERS, "--rename-threshold", "2"])
        self.assertEqual(code, 2)
        self.assertIn("rename threshold", err)

    def test_invalid_sample(self) -> None:
        code, _, err = run_cli(["compare", *ORDERS, "--sample", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--sample must be positive", err)

    def test_narrow_width(self) -> None:
        code, out, _ = run_cli(["compare", *CUSTOMERS, "--width", "40", "--no-color"])
        self.assertEqual(code, 1)
        self.assertLessEqual(max(len(line) for line in out.splitlines()), 40)


