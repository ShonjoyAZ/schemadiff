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


class InferValuesTests(unittest.TestCase):
    def test_mixed_numeric_widens_to_float(self) -> None:
        self.assertEqual(infer_values(["1", "2.5"])[0], FLOAT)
        self.assertEqual(infer_values([1, 2, 3])[0], INT)

    def test_missing_count(self) -> None:
        inferred, missing = infer_values(["1", "", "  ", None, "4"])
        self.assertEqual((inferred, missing), (INT, 3))

    def test_empty_series_is_string(self) -> None:
        self.assertEqual(infer_values([]), (STRING, 0))

    def test_all_null_is_null(self) -> None:
        self.assertEqual(infer_values(["", None]), (NULL, 2))

    def test_dates_and_datetimes_join(self) -> None:
        self.assertEqual(infer_values(["2026-02-11", "2026-02-11T09:00:00Z"])[0], DATETIME)

    def test_text_takes_over(self) -> None:
        self.assertEqual(infer_values([1, "abc"])[0], STRING)

    def test_infer_series_alias(self) -> None:
        self.assertEqual(infer_series(["1", "2"]), INT)


class JoinTests(unittest.TestCase):
    def test_same_type(self) -> None:
        for name in TYPE_NAMES:
            self.assertEqual(join(name, name), name)

    def test_null_is_identity(self) -> None:
        for name in TYPE_NAMES:
            self.assertEqual(join(NULL, name), name)
            self.assertEqual(join(name, NULL), name)

    def test_lattice_rules(self) -> None:
        self.assertEqual(join(INT, FLOAT), FLOAT)
        self.assertEqual(join(DATE, DATETIME), DATETIME)
        self.assertEqual(join(JSON, INT), JSON)
        self.assertEqual(join(JSON, STRING), JSON)
        self.assertEqual(join(BOOL, INT), STRING)
        self.assertEqual(join(DATE, STRING), STRING)

    def test_commutative(self) -> None:
        for left in TYPE_NAMES:
            for right in TYPE_NAMES:
                self.assertEqual(join(left, right), join(right, left))

    def test_join_is_associative_on_samples(self) -> None:
        a = join(join(INT, FLOAT), DATE)
        b = join(INT, join(FLOAT, DATE))
        self.assertEqual(a, b)


class ChangeTests(unittest.TestCase):
    def test_widening_and_narrowing(self) -> None:
        self.assertTrue(is_widening(INT, FLOAT))
        self.assertFalse(is_widening(FLOAT, INT))
        self.assertTrue(is_narrowing(FLOAT, INT))
        self.assertFalse(is_widening(INT, INT))

    def test_describe(self) -> None:
        self.assertEqual(describe_change(INT, INT), "unchanged")
        self.assertIn("integers", describe_change(INT, FLOAT))
        self.assertIn("dates", describe_change(DATE, DATETIME))
        self.assertIn("narrowed", describe_change(FLOAT, INT))
        self.assertIn("changed", describe_change(BOOL, DATETIME))

    def test_compatibility_ordering(self) -> None:
        self.assertEqual(compatibility(INT, INT), 1.0)
        self.assertGreater(compatibility(INT, FLOAT), compatibility(INT, STRING))
        self.assertGreater(compatibility(INT, STRING), compatibility(INT, JSON))
        self.assertGreater(compatibility(INT, FLOAT), compatibility(INT, STRING))
        self.assertEqual(compatibility(NULL, STRING), 0.5)

    def test_rank(self) -> None:
        self.assertLess(rank(INT), rank(FLOAT))
        self.assertLess(rank(STRING), rank(JSON))
        self.assertEqual([rank(name) for name in TYPE_NAMES], sorted(range(len(TYPE_NAMES))))

    def test_type_table_documents_every_type(self) -> None:
        rows = type_table()
        self.assertEqual([row[0] for row in rows], list(TYPE_NAMES))
        self.assertTrue(all(len(row) == 3 for row in rows))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
