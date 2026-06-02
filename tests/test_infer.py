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


class InferValueTests(unittest.TestCase):
    def test_scalars(self) -> None:
        cases = [
            (None, NULL),
            ("", NULL),
            ("   ", NULL),
            (True, BOOL),
            (False, BOOL),
            (7, INT),
            (-1.5, FLOAT),
            (datetime(2026, 2, 11, 9, 0), DATETIME),
            (date(2026, 2, 11), DATE),
            ({"a": 1}, JSON),
            ([1, 2], JSON),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(infer_value(value), expected)

    def test_strings(self) -> None:
        cases = {
            "42": INT,
            "-7": INT,
            "1.5": FLOAT,
            "2e3": FLOAT,
            "true": BOOL,
            "NO": BOOL,
            "2026-02-11": DATE,
            "2026-02-11T09:00:00Z": DATETIME,
            "2026-02-11 09:00:00": DATETIME,
            "2026-02-11T09:00:00.123+02:00": DATETIME,
            "not a number": STRING,
            "2026-13-45": STRING,
            "12,5": STRING,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(infer_value(text), expected)

    def test_bool_is_not_an_int(self) -> None:
        self.assertEqual(infer_value(True), BOOL)
        self.assertEqual(infer_value(1), INT)


