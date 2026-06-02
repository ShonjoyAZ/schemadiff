"""Tests for ``schemadiff.infer``: the type lattice and inference."""

from __future__ import annotations

import unittest
from datetime import date, datetime

from schemadiff.errors import InferError
from schemadiff.infer import (
    BOOL,
    DATE,
    DATETIME,
    FLOAT,
    INT,
    JSON,
    NULL,
    STRING,
    TYPE_NAMES,
    coerce_type,
    compatibility,
    describe_change,
    infer_series,
    infer_value,
    infer_values,
    is_narrowing,
    is_widening,
    join,
    map_sql_type,
    normalize_type,
    rank,
    type_table,
)


class NormalizeTypeTests(unittest.TestCase):
    def test_canonical_names(self) -> None:
        for name in TYPE_NAMES:
            self.assertEqual(normalize_type(name), name)

    def test_sql_spellings(self) -> None:
        cases = {
            "VARCHAR(255)": STRING,
            "character varying(20)": STRING,
            "TEXT": STRING,
            "uuid": STRING,
            "BOOLEAN": BOOL,
            "TINYINT(1)": BOOL,
            "SERIAL": INT,
            "BIGINT": INT,
            "int unsigned": INT,
            "NUMERIC(10, 2)": FLOAT,
            "DOUBLE PRECISION": FLOAT,
            "money": FLOAT,
            "DATE": DATE,
            "TIMESTAMP": DATETIME,
            "timestamp with time zone": DATETIME,
            "TIMESTAMPTZ": DATETIME,
            "JSONB": JSON,
            "text[]": STRING,
        }
        for spelling, expected in cases.items():
            with self.subTest(spelling=spelling):
                self.assertEqual(normalize_type(spelling), expected)

    def test_unknown_and_empty(self) -> None:
        with self.assertRaises(InferError):
            normalize_type("geometry")
        with self.assertRaises(InferError):
            normalize_type("   ")
        with self.assertRaises(InferError):
            normalize_type(None)

    def test_coerce_falls_back(self) -> None:
        self.assertEqual(coerce_type("geometry"), STRING)
        self.assertEqual(coerce_type("geometry", fallback=JSON), JSON)
        self.assertEqual(map_sql_type("POINT"), STRING)
        self.assertEqual(map_sql_type("BIGINT"), INT)


