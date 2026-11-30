"""Load schemas from CSV, JSONL, SQL DDL files and Python dictionaries.

Every loader returns the same :class:`~schemadiff.model.Table` shape, so the
diff engine never needs to know where a schema came from.  Loaders are
tolerant: a ragged CSV row, a JSONL line that is not an object, or an
``ALTER TABLE`` after the ``CREATE TABLE`` statements are all handled rather
than rejected.  Anything that *cannot* be read at all raises
:class:`~schemadiff.errors.SourceError` with the offending path.
"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .errors import SourceError
from .infer import STRING, infer_values, map_sql_type
from .model import Column, Schema, Table

CSV_DELIMITERS: dict[str, str] = {
    ".csv": ",",
    ".tsv": "\t",
    ".tab": "\t",
    ".psv": "|",
}
JSON_EXTENSIONS: frozenset[str] = frozenset({".jsonl", ".ndjson", ".json"})
SQL_EXTENSIONS: frozenset[str] = frozenset({".sql", ".ddl"})

DEFAULT_SAMPLE = 1000

_IDENT = r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][\w$]*)'
_CREATE_RE = re.compile(
    rf"(?is)^\s*CREATE\s+(?:TEMPORARY\s+|TEMP\s+|UNLOGGED\s+)?TABLE\s+"
    rf"(?:IF\s+NOT\s+EXISTS\s+)?({_IDENT}(?:\s*\.\s*{_IDENT})?)\s*\("
)
_ALTER_RE = re.compile(rf"(?is)^\s*ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?({_IDENT}(?:\s*\.\s*{_IDENT})?)\s+(.*)$")
_ADD_RE = re.compile(rf"(?is)^ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?({_IDENT}.*)$")
_DROP_RE = re.compile(rf"(?is)^DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?({_IDENT})\s*$")
_RENAME_COLUMN_RE = re.compile(rf"(?is)^RENAME\s+COLUMN\s+({_IDENT})\s+TO\s+({_IDENT})\s*$")
_RENAME_TABLE_RE = re.compile(rf"(?is)^RENAME\s+TO\s+({_IDENT})\s*$")
_ALTER_TYPE_RE = re.compile(
    rf"(?is)^(?:ALTER|MODIFY|CHANGE)\s+(?:COLUMN\s+)?({_IDENT})\s+(?:SET\s+DATA\s+TYPE\s+|TYPE\s+|)(.+)$"
)
_CONSTRAINT_START = re.compile(
    r"(?is)^\s*(?:CONSTRAINT|PRIMARY\s+KEY|UNIQUE|FOREIGN\s+KEY|CHECK|INDEX|KEY|EXCLUDE|LIKE|PARTITION|FULLTEXT|SPATIAL)\b"
)
_TYPE_STOP = re.compile(
    r"(?i)\b(?:NOT\s+NULL|NULL|DEFAULT|PRIMARY\s+KEY|UNIQUE|REFERENCES|CHECK|GENERATED|COLLATE|"
    r"AUTO_INCREMENT|AUTOINCREMENT|COMMENT|CONSTRAINT)\b"
)


# --------------------------------------------------------------------------- #
# dispatch
# --------------------------------------------------------------------------- #
def detect_kind(path: str | Path) -> str:
    """Guess the loader for ``path`` from its extension.

    Raises:
        SourceError: when the extension is not supported.
    """
    suffix = Path(path).suffix.lower()
    if suffix in CSV_DELIMITERS:
        return "csv"
    if suffix in JSON_EXTENSIONS:
        return "jsonl"
    if suffix in SQL_EXTENSIONS:
        return "sql"
    supported = ", ".join(sorted(CSV_DELIMITERS) + sorted(JSON_EXTENSIONS) + sorted(SQL_EXTENSIONS))
    raise SourceError(f"cannot detect a schema format for {path!s}: expected one of {supported}")


def load_schema(
    path: str | Path,
    *,
    sample: int | None = None,
    table_name: str | None = None,
    delimiter: str | None = None,
    encoding: str = "utf-8",
) -> Schema:
    """Load any supported file as a :class:`Schema`."""
    target = Path(path)
    kind = detect_kind(target)
    if kind == "csv":
        table = from_csv(
            target,
            sample=sample,
            table_name=table_name,
            delimiter=delimiter,
            encoding=encoding,
        )
        return Schema.from_table(table)
    if kind == "jsonl":
        table = from_jsonl(target, sample=sample, table_name=table_name, encoding=encoding)
        return Schema.from_table(table)
    return from_sql_file(target, encoding=encoding)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def normalize_headers(headers: Sequence[str]) -> list[str]:
    """Strip, fill and de-duplicate header names.

    >>> normalize_headers([" id ", "", "id"])
    ['id', 'column_2', 'id_2']
    """
    names: list[str] = []
    seen: dict[str, int] = {}
    for index, header in enumerate(headers, start=1):
        name = header.strip().lstrip("\ufeff") or f"column_{index}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        seen.setdefault(name, 1)
        names.append(name)
    return names


def _open_text(path: Path, encoding: str):
    try:
        return path.open("r", encoding=encoding, errors="replace", newline="")
    except OSError as exc:
        raise SourceError(f"cannot read {path}: {exc.strerror or exc}") from exc


def _table_from_rows(
    headers: Sequence[str],
    rows: Iterable[Sequence[str]],
    *,
    name: str,
    source: str | None,
    metadata: Mapping[str, Any],
    sample: int | None,
) -> Table:
    """Infer a table from string rows, padding short rows with empty cells."""
    columns: list[Column] = []
    values: list[list[str]] = [[] for _ in headers]
    ragged = 0
    count = 0
    for row in rows:
        if sample is not None and count >= sample:
            break
        count += 1
        if len(row) != len(headers):
            ragged += 1
        for index in range(len(headers)):
            values[index].append(row[index].strip() if index < len(row) else "")
    for index, header in enumerate(headers):
        inferred, missing = infer_values(values[index])
        columns.append(Column(name=header, type=inferred, nullable=missing > 0))
    details = dict(metadata)
    details.update({"ragged_rows": ragged, "sampled_rows": count})
    return Table(
        name=name,
        columns=tuple(columns),
        row_count=count,
        sample_size=count,
        source=source,
        metadata=details,
    )


def _table_from_documents(
    documents: Sequence[Mapping[str, Any]],
    *,
    name: str,
    source: str | None,
    metadata: Mapping[str, Any],
    sample: int | None,
) -> Table:
    """Infer a table from a list of JSON-like documents."""
    selected = documents if sample is None else documents[:sample]
    keys: list[str] = []
    for document in selected:
        for key in document:
            if key not in keys:
                keys.append(key)
    columns: list[Column] = []
    for key in keys:
        present = [document.get(key) for document in selected]
        inferred, missing = infer_values(present)
        columns.append(Column(name=key, type=inferred, nullable=missing > 0))
    details = dict(metadata)
    details["sampled_documents"] = len(selected)
    return Table(
        name=name,
        columns=tuple(columns),
        row_count=len(selected),
        sample_size=len(selected),
        source=source,
        metadata=details,
    )


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
def from_csv(
    path: str | Path,
    *,
    delimiter: str | None = None,
    sample: int | None = None,
    table_name: str | None = None,
    encoding: str = "utf-8",
) -> Table:
    """Infer a table from a delimited text file with a header row."""
    target = Path(path)
    separator = delimiter or CSV_DELIMITERS.get(target.suffix.lower())
    if not separator:
        raise SourceError(f"no delimiter known for {target} - pass delimiter=")
    with _open_text(target, encoding) as handle:
        reader = csv.reader(handle, delimiter=separator)
        try:
            header_row = next(reader)
        except StopIteration as exc:
            raise SourceError(f"{target} is empty: no header row") from exc
        headers = normalize_headers(header_row)
        table = _table_from_rows(
            headers,
            reader,
            name=table_name or target.stem,
            source=str(target),
            metadata={"kind": "csv", "delimiter": separator, "encoding": encoding},
            sample=sample,
        )
    return table


# --------------------------------------------------------------------------- #
# JSON lines
# --------------------------------------------------------------------------- #
def read_json_lines(
    path: str | Path,
    *,
    sample: int | None = None,
    encoding: str = "utf-8",
) -> tuple[list[dict[str, Any]], int, int]:
    """Read JSONL documents, returning ``(documents, skipped, lines)``."""
    target = Path(path)
    documents: list[dict[str, Any]] = []
    skipped = 0
    lines = 0
    with _open_text(target, encoding) as handle:
        for line in handle:
            if not line.strip():
                continue
            lines += 1
            try:
                payload = json.loads(line)
            except (json.JSONDecodeError, ValueError):
                skipped += 1
                continue
            if not isinstance(payload, dict):
                skipped += 1
                continue
            if sample is not None and len(documents) >= sample:
                continue
            documents.append(payload)
    if lines == 0:
        raise SourceError(f"{target} contains no JSON documents")
    return documents, skipped, lines


def from_jsonl(
    path: str | Path,
    *,
    sample: int | None = None,
    table_name: str | None = None,
    encoding: str = "utf-8",
) -> Table:
    """Infer a table from JSON Lines documents (one object per line)."""
    target = Path(path)
    documents, skipped, lines = read_json_lines(target, sample=sample, encoding=encoding)
    if not documents:
        raise SourceError(f"{target} contains no JSON objects")
    return _table_from_documents(
        documents,
        name=table_name or target.stem,
        source=str(target),
        metadata={"kind": "jsonl", "skipped_lines": skipped, "total_lines": lines},
        sample=None,
    )


# --------------------------------------------------------------------------- #
# Python dictionaries
# --------------------------------------------------------------------------- #
def from_python_dict(
    data: Mapping[str, Any] | Sequence[Mapping[str, Any]],
    *,
    table_name: str = "mapping",
    sample: int | None = None,
) -> Table:
    """Infer a table from row-oriented or column-oriented Python data.

    >>> table = from_python_dict([{"id": 1}, {"id": 2}])
    >>> table.types()
    {'id': 'int'}
    """
    if isinstance(data, Mapping):
        if data and all(isinstance(value, (list, tuple)) for value in data.values()):
            length = max(len(value) for value in data.values())
            documents: list[dict[str, Any]] = [
                {key: (value[index] if index < len(value) else None) for key, value in data.items()}
                for index in range(length)
            ]
        else:
            documents = [dict(data)]
    elif isinstance(data, (list, tuple)):
        documents = []
        for item in data:
            if not isinstance(item, Mapping):
                raise SourceError("row-oriented input must contain mappings")
            documents.append(dict(item))
        if not documents:
            raise SourceError("no documents to infer from")
    else:
        raise SourceError(f"cannot infer a schema from {type(data).__name__}")
    return _table_from_documents(
        documents,
        name=table_name,
        source=None,
        metadata={"kind": "python"},
        sample=sample,
    )


# --------------------------------------------------------------------------- #
# SQL DDL
# --------------------------------------------------------------------------- #
def strip_sql_comments(text: str) -> str:
    """Remove ``--`` and ``/* */`` comments, preserving line structure."""
    without_block = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"--[^\n]*", "", without_block)


def split_top_level(text: str, separator: str = ",") -> list[str]:
    """Split on ``separator`` outside parentheses and quotes."""
    parts: list[str] = []
    depth = 0
    quote: str | None = None
    current: list[str] = []
    for char in text:
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            continue
        if char in "\"'`":
            quote = char
            current.append(char)
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        if char == separator and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return [part for part in parts if part]


def split_statements(text: str) -> list[str]:
    """Split SQL on semicolons that are not inside quotes or parentheses."""
    return split_top_level(strip_sql_comments(text), separator=";")


def unquote_identifier(identifier: str) -> str:
    """Strip quotes and whitespace from a SQL identifier.

    >>> unquote_identifier('"public"."orders"')
    'public.orders'
    """
    cleaned = identifier.strip()
    for opener, closer in (('"', '"'), ("`", "`"), ("[", "]")):
        if cleaned.startswith(opener) and cleaned.endswith(closer) and len(cleaned) >= 2:
            cleaned = cleaned[1:-1]
    return cleaned


def _table_name(identifier: str) -> tuple[str, str | None]:
    """``public.orders`` → ``("orders", "public")``."""
    cleaned = identifier.replace(" ", "")
    if "." in cleaned:
        parts = cleaned.split(".")
        return unquote_identifier(parts[-1]), unquote_identifier(".".join(parts[:-1]))
    return unquote_identifier(cleaned), None


def _stop_position(rest: str) -> int:
    """Index where a column's type ends and its constraints begin."""
    depth = 0
    for match in re.finditer(r"[()]|[\w$]+", rest):
        token = match.group()
        if token == "(":
            depth += 1
            continue
        if token == ")":
            depth = max(0, depth - 1)
            continue
        if depth == 0 and _TYPE_STOP.match(rest, match.start()):
            return match.start()
    return len(rest)


def parse_column_definition(definition: str) -> Column | None:
    """Parse ``name TYPE [constraints]``; ``None`` for table constraints."""
    text = definition.strip().rstrip(",")
    if not text or _CONSTRAINT_START.match(text):
        return None
    match = re.match(rf"\s*({_IDENT})\s+(.+)$", text, re.S)
    if not match:
        raise SourceError(f"column definition without a type: {definition!r}")
    name = unquote_identifier(match.group(1))
    rest = match.group(2).strip()
    cut = _stop_position(rest)
    raw_type = rest[:cut].strip() or STRING
    canonical = map_sql_type(raw_type)
    not_null = bool(re.search(r"(?i)\bNOT\s+NULL\b|\bPRIMARY\s+KEY\b", rest))
    return Column(
        name=name,
        type=canonical,
        nullable=not not_null,
        metadata={"sql_type": raw_type},
    )


def _matching_paren(text: str, start: int) -> int:
    """Index of the ``)`` matching the ``(`` at ``start``."""
    depth = 0
    quote: str | None = None
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            if char == quote:
                quote = None
            continue
        if char in "\"'`":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
    raise SourceError("unbalanced parentheses in CREATE TABLE")


def parse_create_table(statement: str) -> Table | None:
    """Parse one ``CREATE TABLE`` statement; ``None`` when it is not one."""
    match = _CREATE_RE.match(statement)
    if not match:
        return None
    name, schema_name = _table_name(match.group(1))
    open_index = statement.index("(", match.end() - 1)
    close_index = _matching_paren(statement, open_index)
    body = statement[open_index + 1 : close_index]
    columns: list[Column] = []
    for definition in split_top_level(body):
        column = parse_column_definition(definition)
        if column is not None:
            columns.append(column)
    if not columns:
        raise SourceError(f"table {name!r} declares no columns")
    return Table(
        name=name,
        columns=tuple(columns),
        source=None,
        metadata={"kind": "sql", "schema": schema_name},
    )


def apply_alter_table(tables: dict[str, Table], statement: str) -> str | None:
    """Apply one ``ALTER TABLE`` to ``tables``; returns what happened, if anything."""
    match = _ALTER_RE.match(statement)
    if not match:
        return None
    name, _schema = _table_name(match.group(1))
    action = match.group(2).strip()
    table = tables.get(name)
    if table is None:
        return None

    add = _ADD_RE.match(action)
    if add:
        column = parse_column_definition(add.group(1))
        if column is None or column.name in table:
            return None
        tables[name] = table.with_columns(table.columns + (column,))
        return "add"

    drop = _DROP_RE.match(action)
    if drop:
        target = unquote_identifier(drop.group(1))
        if target not in table:
            return None
        tables[name] = table.with_columns(
            tuple(column for column in table.columns if column.name != target)
        )
        return "drop"

    rename_column = _RENAME_COLUMN_RE.match(action)
    if rename_column:
        old = unquote_identifier(rename_column.group(1))
        new = unquote_identifier(rename_column.group(2))
        if old not in table:
            return None
        columns = []
        for column in table.columns:
            if column.name == old:
                columns.append(Column(new, column.type, column.nullable, metadata=column.metadata))
            else:
                columns.append(column)
        tables[name] = table.with_columns(tuple(columns))
        return "rename_column"

    rename_table = _RENAME_TABLE_RE.match(action)
    if rename_table:
        new_name = _table_name(rename_table.group(1))[0]
        tables[new_name] = Table(
            name=new_name,
            columns=table.columns,
            row_count=table.row_count,
            sample_size=table.sample_size,
            source=table.source,
            metadata=table.metadata,
        )
        del tables[name]
        return "rename_table"

    if re.match(r"(?is)^ALTER\s+COLUMN\s+\S+\s+(?:SET|DROP)\b", action):
        return None
    retype = _ALTER_TYPE_RE.match(action)
    if retype:
        target = unquote_identifier(retype.group(1))
        if target not in table:
            return None
        raw_type = retype.group(2).strip()
        columns = []
        for column in table.columns:
            if column.name == target:
                columns.append(Column(target, map_sql_type(raw_type), column.nullable))
            else:
                columns.append(column)
        tables[name] = table.with_columns(tuple(columns))
        return "retype"
    return None


def parse_sql(text: str, *, source: str | None = None, name: str | None = None) -> Schema:
    """Parse DDL text into a :class:`Schema`.

    Raises:
        SourceError: when no ``CREATE TABLE`` statement is found.
    """
    tables: dict[str, Table] = {}
    applied = 0
    for statement in split_statements(text):
        if not statement:
            continue
        if statement.lstrip().upper().startswith("CREATE"):
            table = parse_create_table(statement)
            if table is not None:
                tables[table.name] = Table(
                    name=table.name,
                    columns=table.columns,
                    source=source,
                    metadata=table.metadata,
                )
            continue
        if statement.lstrip().upper().startswith("ALTER"):
            if apply_alter_table(tables, statement):
                applied += 1
    if not tables:
        raise SourceError(f"no CREATE TABLE statement found in {source or 'SQL input'}")
    return Schema(
        tables=tuple(tables[table] for table in sorted(tables)),
        source=source or name,
        metadata={"kind": "sql", "alter_statements_applied": applied},
    )


def from_sql_file(path: str | Path, *, encoding: str = "utf-8") -> Schema:
    """Load a ``.sql``/``.ddl`` file as a :class:`Schema`."""
    target = Path(path)
    with _open_text(target, encoding) as handle:
        text = handle.read()
    if not text.strip():
        raise SourceError(f"{target} is empty")
    return parse_sql(text, source=str(target), name=target.stem)
