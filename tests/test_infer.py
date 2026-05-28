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


