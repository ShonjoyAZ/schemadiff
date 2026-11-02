"""Tests for ``schemadiff.sources``: CSV, JSONL, dict and SQL loaders."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from schemadiff.errors import SourceError
from schemadiff.sources import (
    apply_alter_table,
    detect_kind,
    from_csv,
    from_jsonl,
    from_python_dict,
    from_sql_file,
    load_schema,
    normalize_headers,
    parse_column_definition,
    parse_create_table,
    parse_sql,
    read_json_lines,
    split_statements,
    split_top_level,
    strip_sql_comments,
    unquote_identifier,
)

from .support import data_path


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path


class DetectKindTests(unittest.TestCase):
    def test_extensions(self) -> None:
        cases = {
            "a.csv": "csv",
            "a.TSV": "csv",
            "a.tab": "csv",
            "a.psv": "csv",
            "a.jsonl": "jsonl",
            "a.ndjson": "jsonl",
            "a.json": "jsonl",
            "a.sql": "sql",
            "a.DDL": "sql",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(detect_kind(name), expected)

    def test_unknown_extension(self) -> None:
        with self.assertRaises(SourceError):
            detect_kind("a.xlsx")


class HeaderTests(unittest.TestCase):
    def test_normalize(self) -> None:
        self.assertEqual(
            normalize_headers([" id ", "", "id", "\ufeffname"]),
            ["id", "column_2", "id_2", "name"],
        )


