"""Tests for ``schemadiff.render``: tables, tiers, JSON and Markdown."""

from __future__ import annotations

import json
import unittest

from schemadiff.compare import ChangeKind, diff_schemas
from schemadiff.migrate import HeaderMapping
from schemadiff.model import Column, Schema, Table
from schemadiff.render import (
    EXIT_DIFFERENCES,
    EXIT_ERROR,
    EXIT_IDENTICAL,
    Style,
    change_rows,
    exit_label,
    heading,
    markdown_rows,
    pad,
    render_diff,
    render_headers,
    render_inferred,
    render_json,
    render_markdown,
    render_report,
    render_type_lattice,
    resolve_width,
    strip_ansi,
    summary_line,
    table,
    truncate,
    visible_width,
)

from .support import load


def report():
    return diff_schemas(load("orders_before.csv"), load("orders_after.csv"))


def customers_report():
    return diff_schemas(load("customers_before.csv"), load("customers_after.csv"))


