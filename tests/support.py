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


def load(name: str, **kwargs) -> Schema:
    """Load a fixture through the real source dispatch."""
    from schemadiff.sources import load_schema

    return load_schema(data_path(name), **kwargs)


def run_cli(argv: Sequence[str]) -> tuple[int, str, str]:
    """Run the CLI in-process and capture ``(exit code, stdout, stderr)``."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()
