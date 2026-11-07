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


class CsvTests(TempDirTestCase):
    def test_fixture_schema(self) -> None:
        table = from_csv(data_path("customers_before.csv"))
        self.assertEqual(table.name, "customers_before")
        self.assertEqual(
            table.types(),
            {
                "id": "int",
                "email": "string",
                "full_name": "string",
                "signup_date": "date",
                "age": "int",
                "is_active": "bool",
                "fax": "string",
            },
        )
        self.assertFalse(table.require("id").nullable)
        self.assertTrue(table.require("fax").nullable)
        self.assertEqual(table.row_count, 3)
        self.assertEqual(table.metadata["kind"], "csv")

    def test_sample_limit(self) -> None:
        table = from_csv(data_path("customers_before.csv"), sample=1)
        self.assertEqual(table.row_count, 1)

    def test_table_name_override(self) -> None:
        self.assertEqual(from_csv(data_path("orders_before.csv"), table_name="orders").name, "orders")

    def test_custom_delimiter(self) -> None:
        path = self.write("data.csv", "id;city\n1;Berlin\n2;Paris\n")
        table = from_csv(path, delimiter=";")
        self.assertEqual(table.names, ("id", "city"))
        self.assertEqual(table.types(), {"id": "int", "city": "string"})

    def test_ragged_rows_are_padded_and_counted(self) -> None:
        path = self.write("ragged.csv", "a,b,c\n1,2,3\n4,5\n6,7,8,9\n")
        table = from_csv(path)
        self.assertEqual(table.row_count, 3)
        self.assertEqual(table.metadata["ragged_rows"], 2)
        self.assertEqual(table.types()["c"], "int")
        self.assertTrue(table.require("c").nullable)

    def test_empty_header_cells_and_duplicates(self) -> None:
        path = self.write("dupes.csv", ",id,id\nx,1,2\n")
        table = from_csv(path)
        self.assertEqual(table.names, ("column_1", "id", "id_2"))

    def test_empty_file_raises(self) -> None:
        path = self.write("empty.csv", "")
        with self.assertRaises(SourceError):
            from_csv(path)

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(SourceError):
            from_csv(self.dir / "nope.csv")

    def test_missing_delimiter(self) -> None:
        path = self.write("data.txt", "id,name\n1,a\n")
        with self.assertRaises(SourceError):
            from_csv(path)
        self.assertEqual(from_csv(path, delimiter=",").names, ("id", "name"))


class JsonlTests(TempDirTestCase):
    def test_fixture_schema(self) -> None:
        table = from_jsonl(data_path("events_before.jsonl"))
        self.assertEqual(table.names, ("event_id", "type", "ts", "user", "score", "payload"))
        self.assertEqual(
            table.types(),
            {
                "event_id": "int",
                "type": "string",
                "ts": "datetime",
                "user": "int",
                "score": "float",
                "payload": "json",
            },
        )
        self.assertFalse(table.require("event_id").nullable)
        self.assertEqual(table.row_count, 3)

    def test_missing_keys_make_columns_nullable(self) -> None:
        path = self.write(
            "docs.jsonl",
            '{"a": 1}\n{"a": 2, "b": "x"}\n',
        )
        table = from_jsonl(path)
        self.assertEqual(table.names, ("a", "b"))
        self.assertTrue(table.require("b").nullable)
        self.assertFalse(table.require("a").nullable)

    def test_skips_broken_and_non_object_lines(self) -> None:
        path = self.write("mixed.jsonl", '{"a": 1}\nnot json\n[1, 2]\n\n{"a": 2}\n')
        documents, skipped, lines = read_json_lines(path)
        self.assertEqual(len(documents), 2)
        self.assertEqual(skipped, 2)
        self.assertEqual(lines, 4)
        self.assertEqual(from_jsonl(path).metadata["skipped_lines"], 2)

    def test_empty_file_raises(self) -> None:
        path = self.write("empty.jsonl", "\n\n")
        with self.assertRaises(SourceError):
            from_jsonl(path)

    def test_sample_applies_to_reading(self) -> None:
        path = self.write("many.jsonl", "\n".join(json.dumps({"a": index}) for index in range(10)) + "\n")
        documents, _, _ = read_json_lines(path, sample=3)
        self.assertEqual(len(documents), 3)


class PythonDictTests(unittest.TestCase):
    def test_row_oriented(self) -> None:
        table = from_python_dict([{"id": 1, "tag": "a"}, {"id": 2, "tag": "b"}], table_name="rows")
        self.assertEqual(table.name, "rows")
        self.assertEqual(table.types(), {"id": "int", "tag": "string"})

    def test_column_oriented(self) -> None:
        table = from_python_dict({"id": [1, 2, 3], "score": [0.5, None, 0.75]})
        self.assertEqual(table.types(), {"id": "int", "score": "float"})
        self.assertTrue(table.require("score").nullable)
        self.assertEqual(table.row_count, 3)

    def test_uneven_columns_are_padded(self) -> None:
        table = from_python_dict({"id": [1, 2], "note": ["only one"]})
        self.assertEqual(table.row_count, 2)
        self.assertTrue(table.require("note").nullable)

    def test_single_mapping(self) -> None:
        table = from_python_dict({"flag": True, "when": "2026-02-11"})
        self.assertEqual(table.types(), {"flag": "bool", "when": "date"})

    def test_invalid_input(self) -> None:
        with self.assertRaises(SourceError):
            from_python_dict([1, 2, 3])  # type: ignore[list-item]
        with self.assertRaises(SourceError):
            from_python_dict("nope")  # type: ignore[arg-type]
        with self.assertRaises(SourceError):
            from_python_dict([])


class SqlHelperTests(unittest.TestCase):
    def test_strip_comments(self) -> None:
        text = "SELECT 1; -- trailing\n/* block\ncomment */ SELECT 2;"
        cleaned = strip_sql_comments(text)
        self.assertNotIn("trailing", cleaned)
        self.assertNotIn("block", cleaned)
        self.assertIn("SELECT 1", cleaned)

    def test_split_top_level(self) -> None:
        self.assertEqual(
            split_top_level("a INT, b NUMERIC(10, 2), c TEXT"),
            ["a INT", "b NUMERIC(10, 2)", "c TEXT"],
        )

    def test_split_statements(self) -> None:
        self.assertEqual(len(split_statements("CREATE TABLE a (x INT); CREATE TABLE b (y INT);")), 2)

    def test_unquote_identifier(self) -> None:
        self.assertEqual(unquote_identifier('"orders"'), "orders")
        self.assertEqual(unquote_identifier("`orders`"), "orders")
        self.assertEqual(unquote_identifier("[orders]"), "orders")
        self.assertEqual(unquote_identifier("orders"), "orders")


class SqlParsingTests(unittest.TestCase):
    def test_parse_column_definition(self) -> None:
        cases = {
            "id SERIAL PRIMARY KEY": ("id", "int", False),
            "email VARCHAR(255) NOT NULL": ("email", "string", False),
            "total NUMERIC(10, 2) DEFAULT 0": ("total", "float", True),
            "created_at TIMESTAMP WITH TIME ZONE NULL": ("created_at", "datetime", True),
            "meta JSONB": ("meta", "json", True),
            '"weird name" TEXT': ("weird name", "string", True),
            "score DOUBLE PRECISION": ("score", "float", True),
        }
        for definition, expected in cases.items():
            with self.subTest(definition=definition):
                column = parse_column_definition(definition)
                self.assertIsNotNone(column)
                self.assertEqual((column.name, column.type, column.nullable), expected)

    def test_table_constraints_are_skipped(self) -> None:
        for definition in (
            "PRIMARY KEY (id)",
            "UNIQUE (email)",
            "CONSTRAINT fk FOREIGN KEY (a) REFERENCES b(id)",
            "CHECK (total > 0)",
            "KEY idx (email)",
        ):
            with self.subTest(definition=definition):
                self.assertIsNone(parse_column_definition(definition))

    def test_definition_without_type(self) -> None:
        with self.assertRaises(SourceError):
            parse_column_definition("just_a_name")

    def test_parse_create_table(self) -> None:
        table = parse_create_table(
            "CREATE TABLE IF NOT EXISTS public.orders (id BIGINT PRIMARY KEY, note TEXT)"
        )
        self.assertIsNotNone(table)
        self.assertEqual(table.name, "orders")
        self.assertEqual(table.metadata["schema"], "public")
        self.assertEqual(table.names, ("id", "note"))

    def test_non_create_statement(self) -> None:
        self.assertIsNone(parse_create_table("DROP TABLE orders"))

    def test_table_without_columns(self) -> None:
        with self.assertRaises(SourceError):
            parse_create_table("CREATE TABLE empty ()")

    def test_unbalanced_parentheses(self) -> None:
        with self.assertRaises(SourceError):
            parse_create_table("CREATE TABLE broken (id INT")

    def test_parse_sql_applies_alters(self) -> None:
        schema = parse_sql(
            """
            CREATE TABLE t (id INT NOT NULL, note TEXT);
            ALTER TABLE t ADD COLUMN amount NUMERIC(8,2);
            ALTER TABLE t RENAME COLUMN note TO comment;
            ALTER TABLE t ALTER COLUMN id TYPE BIGINT;
            ALTER TABLE t DROP COLUMN amount;
            ALTER TABLE missing ADD COLUMN x INT;
            """
        )
        table = schema.single()
        self.assertEqual(table.names, ("id", "comment"))
        self.assertEqual(table.require("id").type, "int")
        self.assertEqual(schema.metadata["alter_statements_applied"], 4)

    def test_parse_sql_without_create(self) -> None:
        with self.assertRaises(SourceError):
            parse_sql("SELECT 1;")

    def test_apply_alter_table_on_unknown_table(self) -> None:
        self.assertIsNone(apply_alter_table({}, "ALTER TABLE t ADD COLUMN x INT"))

    def test_fixture_file(self) -> None:
        schema = from_sql_file(data_path("warehouse_before.sql"))
        self.assertEqual(schema.names, ("customers", "orders"))
        customers = schema.table("customers")
        self.assertIsNotNone(customers)
        self.assertEqual(customers.names, ("id", "email", "cust_id", "created_at"))
        self.assertEqual(customers.require("id").type, "int")
        self.assertEqual(customers.require("created_at").type, "date")
        self.assertEqual(schema.table("orders").require("notes").type, "string")

    def test_fixture_after_file_applies_alter(self) -> None:
        schema = from_sql_file(data_path("warehouse_after.sql"))
        orders = schema.table("orders")
        self.assertIn("currency", orders)
        self.assertEqual(orders.require("status").type, "string")

    def test_empty_sql_file(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.sql"
            path.write_text("\n\n", encoding="utf-8")
            with self.assertRaises(SourceError):
                from_sql_file(path)


class LoadSchemaTests(unittest.TestCase):
    def test_dispatch(self) -> None:
        for name in ("customers_before.csv", "events_before.jsonl", "warehouse_before.sql"):
            with self.subTest(name=name):
                schema = load_schema(data_path(name))
                self.assertGreaterEqual(len(schema), 1)

    def test_table_name_for_csv(self) -> None:
        self.assertEqual(load_schema(data_path("orders_before.csv"), table_name="o").single().name, "o")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
