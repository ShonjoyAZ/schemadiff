"""Shared helpers for the schemadiff test suite."""

from __future__ import annotations

import contextlib
import io
from collections.abc import Sequence
from pathlib import Path

from schemadiff.cli import main
from schemadiff.model import Schema

DATA = Path(__file__).parent / "data"


def data_path(name: str) -> Path:
    """Absolute path of a fixture file."""
    path = DATA / name
    if not path.exists():  # pragma: no cover - guards against fixture typos
        raise FileNotFoundError(f"missing fixture: {path}")
    return path


def fixture(name: str) -> str:
    """Fixture path as a string, ready for argv."""
    return str(data_path(name))


