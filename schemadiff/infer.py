"""Type inference and the canonical type lattice.

Every value seen by schemadiff is reduced to one of eight canonical types::

    null < bool, int < float, date < datetime, string, json

The lattice answers one question: what is the *smallest* type that can hold
both sides?  ``join`` computes it, so a column of ``1`` and ``2.5`` becomes
``float``, a column of ``2026-02-11`` and ``2026-02-11T09:00:00Z`` becomes
``datetime``, and anything mixed with free text becomes ``string``.

Rules:

===========  ==========================  ==================
left         right                       result
===========  ==========================  ==================
X            X                           X
null         X                           X
int          float                       float
date         datetime                    datetime
json         anything                    json
anything     anything else               string
===========  ==========================  ==================
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from .errors import InferError

NULL = "null"
BOOL = "bool"
INT = "int"
FLOAT = "float"
DATE = "date"
DATETIME = "datetime"
STRING = "string"
JSON = "json"

#: Canonical type names, from narrowest to widest.
TYPE_NAMES: tuple[str, ...] = (NULL, BOOL, INT, FLOAT, DATE, DATETIME, STRING, JSON)
_RANK: dict[str, int] = {name: index for index, name in enumerate(TYPE_NAMES)}

INT_RE = re.compile(r"^[+-]?\d+$")
FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?$")
DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d{1,9})?(?:Z|[+-]\d{2}:?\d{2})?$"
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TRUE_WORDS = frozenset({"true", "yes", "on"})
FALSE_WORDS = frozenset({"false", "no", "off"})

_SIZE_SUFFIX = re.compile(r"\([^)]*\)")
_ARRAY_SUFFIX = re.compile(r"(\[\])+$")

_ALIASES: dict[str, str] = {
    # null
    "null": NULL,
    "none": NULL,
    "nil": NULL,
    "missing": NULL,
    # bool
    "bool": BOOL,
    "boolean": BOOL,
    "bit": BOOL,
    "tinyint(1)": BOOL,
    # integers
    "int": INT,
    "integer": INT,
    "int2": INT,
    "int4": INT,
    "int8": INT,
    "smallint": INT,
    "bigint": INT,
    "tinyint": INT,
    "mediumint": INT,
    "serial": INT,
    "bigserial": INT,
    "smallserial": INT,
    "long": INT,
    # floating point and decimals
    "float": FLOAT,
    "float4": FLOAT,
    "float8": FLOAT,
    "double": FLOAT,
    "double precision": FLOAT,
    "real": FLOAT,
    "numeric": FLOAT,
    "decimal": FLOAT,
    "dec": FLOAT,
    "money": FLOAT,
    "number": FLOAT,
    # temporal
    "date": DATE,
    "datetime": DATETIME,
    "timestamp": DATETIME,
    "timestamptz": DATETIME,
    "timestamp with time zone": DATETIME,
    "timestamp without time zone": DATETIME,
    # text
    "string": STRING,
    "str": STRING,
    "text": STRING,
    "varchar": STRING,
    "nvarchar": STRING,
    "char": STRING,
    "nchar": STRING,
    "character": STRING,
    "character varying": STRING,
    "varchar2": STRING,
    "clob": STRING,
    "bpchar": STRING,
    "uuid": STRING,
    "enum": STRING,
    "blob": STRING,
    "bytea": STRING,
    "binary": STRING,
    "varbinary": STRING,
    "name": STRING,
    "time": STRING,
    # structured
    "json": JSON,
    "jsonb": JSON,
    "object": JSON,
    "array": JSON,
    "dict": JSON,
    "map": JSON,
    "record": JSON,
}

#: Human readable notes used by the renderer when a type changes.
LATTICE_NOTES: dict[tuple[str, str], str] = {
    (INT, FLOAT): "integers became decimals",
    (DATE, DATETIME): "dates gained a time component",
    (BOOL, STRING): "booleans became text",
    (INT, STRING): "numbers became text",
    (FLOAT, STRING): "decimals became text",
    (DATETIME, STRING): "timestamps became text",
}


def normalize_type(raw: str) -> str:
    """Canonical type name for ``raw``.

    >>> normalize_type("VARCHAR(255)")
    'string'
    >>> normalize_type("Timestamp with time zone")
    'datetime'

    Raises:
        InferError: when the name is not part of the lattice.
    """
    if raw is None:
        raise InferError("no type given")
    text = " ".join(str(raw).strip().lower().split())
    if not text:
        raise InferError("no type given")
    text = _ARRAY_SUFFIX.sub("", text)
    base = " ".join(_SIZE_SUFFIX.sub("", text).split())
    unsigned = base.split(" unsigned")[0]
    for candidate in (text, base, unsigned):
        if candidate in _ALIASES:
            return _ALIASES[candidate]
        if candidate in _RANK:
            return candidate
    raise InferError(f"unknown type: {raw!r}")


def coerce_type(raw: str, fallback: str = STRING) -> str:
    """Like :func:`normalize_type` but never raises."""
    try:
        return normalize_type(raw)
    except InferError:
        return fallback


def map_sql_type(sql_type: str) -> str:
    """Map a SQL type spelling onto the lattice, defaulting to ``string``."""
    return coerce_type(sql_type)


def rank(type_name: str) -> int:
    """Position of ``type_name`` in the lattice (narrowest first)."""
    return _RANK[normalize_type(type_name)]


def join(left: str, right: str) -> str:
    """Least upper bound of two types.

    >>> join("int", "float")
    'float'
    >>> join("date", "datetime")
    'datetime'
    >>> join("int", "string")
    'string'
    """
    left_type = normalize_type(left)
    right_type = normalize_type(right)
    if left_type == right_type:
        return left_type
    if left_type == NULL:
        return right_type
    if right_type == NULL:
        return left_type
    if {left_type, right_type} == {INT, FLOAT}:
        return FLOAT
    if {left_type, right_type} == {DATE, DATETIME}:
        return DATETIME
    if JSON in (left_type, right_type):
        return JSON
    return STRING


def infer_value(value: Any) -> str:
    """Infer the canonical type of a single value.

    >>> infer_value("42")
    'int'
    >>> infer_value("2026-02-11")
    'date'
    >>> infer_value({"a": 1})
    'json'
    >>> infer_value(None)
    'null'
    """
    if value is None:
        return NULL
    if isinstance(value, bool):
        return BOOL
    if isinstance(value, int):
        return INT
    if isinstance(value, float):
        return FLOAT
    if isinstance(value, datetime):
        return DATETIME
    if isinstance(value, date):
        return DATE
    if isinstance(value, (dict, list, tuple, set)):
        return JSON
    text = str(value).strip()
    if not text:
        return NULL
    lowered = text.lower()
    if lowered in TRUE_WORDS or lowered in FALSE_WORDS:
        return BOOL
    if INT_RE.match(text):
        return INT
    if FLOAT_RE.match(text):
        return FLOAT
    if DATETIME_RE.match(text):
        try:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return STRING
        return DATETIME
    if DATE_RE.match(text):
        try:
            date.fromisoformat(text)
        except ValueError:
            return STRING
        return DATE
    return STRING


def infer_values(values: Iterable[Any]) -> tuple[str, int]:
    """Infer a column type, returning ``(type, missing_count)``."""
    inferred = NULL
    missing = 0
    seen = 0
    for value in values:
        seen += 1
        kind = infer_value(value)
        if kind == NULL:
            missing += 1
        inferred = join(inferred, kind)
    if seen == 0:
        return STRING, 0
    return inferred, missing


def infer_series(values: Iterable[Any]) -> str:
    """Infer a column type without the missing count."""
    return infer_values(values)[0]


def is_widening(old: str, new: str) -> bool:
    """True when ``new`` can hold every value of ``old``."""
    old_type, new_type = normalize_type(old), normalize_type(new)
    return old_type != new_type and join(old_type, new_type) == new_type


def is_narrowing(old: str, new: str) -> bool:
    """True when ``new`` is strictly narrower than ``old``."""
    old_type, new_type = normalize_type(old), normalize_type(new)
    return old_type != new_type and join(old_type, new_type) == old_type


def describe_change(old: str, new: str) -> str:
    """One-line explanation of a type change."""
    old_type, new_type = normalize_type(old), normalize_type(new)
    if old_type == new_type:
        return "unchanged"
    if (old_type, new_type) in LATTICE_NOTES:
        return LATTICE_NOTES[(old_type, new_type)]
    if is_widening(old_type, new_type):
        return f"widened {old_type} to {new_type}"
    if is_narrowing(old_type, new_type):
        return f"narrowed {old_type} to {new_type} (values may not fit)"
    return f"changed {old_type} to {new_type}"


def compatibility(old: str, new: str) -> float:
    """How plausible it is that a column kept its meaning across a type change.

    Used by rename detection: two names only get paired when their types are at
    least loosely compatible.  Numeric and temporal widenings score highest;
    anything that involves free text or JSON scores low.
    """
    old_type, new_type = normalize_type(old), normalize_type(new)
    if old_type == new_type:
        return 1.0
    if NULL in (old_type, new_type):
        return 0.5
    if JSON in (old_type, new_type):
        return 0.3
    pair = frozenset({old_type, new_type})
    if pair in (frozenset({INT, FLOAT}), frozenset({DATE, DATETIME})):
        return 0.7
    if STRING in pair:
        return 0.35
    if is_widening(old_type, new_type):
        return 0.5
    if is_narrowing(old_type, new_type):
        return 0.4
    return 0.1


def type_table() -> list[tuple[str, str, str]]:
    """``(type, accepted values, widens to)`` rows for documentation output."""
    return [
        (NULL, "empty cells, JSON null", "every other type"),
        (BOOL, "true/false/yes/no/on/off", "string"),
        (INT, "-7, 42, 1000000", "float, string"),
        (FLOAT, "1.5, 2e3, -0.25", "string"),
        (DATE, "2026-02-11", "datetime, string"),
        (DATETIME, "2026-02-11T09:00:00Z", "string"),
        (STRING, "anything else", "json"),
        (JSON, "JSON objects and arrays", "—"),
    ]
