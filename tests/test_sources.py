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


