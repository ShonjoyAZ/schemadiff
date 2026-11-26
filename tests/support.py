"""Shared helpers for the schemadiff test suite."""

from __future__ import annotations

import contextlib
import io
from collections.abc import Sequence
from pathlib import Path

from schemadiff.cli import main
from schemadiff.model import Schema

DATA = Path(__file__).parent / "data"


