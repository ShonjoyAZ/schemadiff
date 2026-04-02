"""Tests for ``schemadiff.compare``: change classes and rename detection."""

from __future__ import annotations

import json
import unittest

from schemadiff.compare import (
    ChangeKind,
    ColumnChange,
    TableStatus,
    diff_schemas,
    diff_tables,
    pair_score,
)
from schemadiff.errors import CompareError
from schemadiff.model import Column, Schema, Table

from .support import load


