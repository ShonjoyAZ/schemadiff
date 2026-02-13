"""The ``schemadiff`` command line.

Three subcommands share the loaders and the diff engine::

    schemadiff compare before.csv after.csv       # what changed
    schemadiff compare a.sql b.sql --markdown     # report for a pull request
    schemadiff infer events.jsonl                 # inferred columns and types
    schemadiff infer --types                      # the type lattice itself
    schemadiff suggest before.sql after.sql       # runnable migration + header map

Exit codes: ``0`` identical, ``1`` differences found, ``2`` error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from . import PROG, __version__
from .compare import DEFAULT_RENAME_THRESHOLD, diff_schemas
from .errors import SchemaError
from .infer import type_table
from .migrate import DIALECTS, header_mapping, migration_script
from .model import Schema
from .render import (
    EXIT_ERROR,
    EXIT_IDENTICAL,
    Style,
    render_headers,
    render_inferred,
    render_json,
    render_markdown,
    render_report,
    render_type_lattice,
    resolve_width,
)
from .sources import load_schema


