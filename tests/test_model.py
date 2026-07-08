"""Tests for ``schemadiff.model``: columns, tables, schemas and equality."""

from __future__ import annotations

import unittest

from schemadiff.errors import SchemaError
from schemadiff.model import Column, Schema, Table


