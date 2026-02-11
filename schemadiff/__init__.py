"""schemadiff — compare table schemas and describe the migration.

Modules:

``errors``      exception hierarchy shared by every layer
``model``       :class:`Column`, :class:`Table` and :class:`Schema` dataclasses
``infer``       type inference and the canonical type lattice
``sources``     CSV, JSONL, SQL DDL and Python-dict loaders
``similarity``  name similarity used by rename detection
``compare``     the diff engine
``migrate``     SQL ``ALTER TABLE`` suggestions and CSV header mapping
``render``      terminal, JSON and Markdown output plus exit codes
``cli``         the ``schemadiff`` command line
"""

from __future__ import annotations

__version__ = "0.8.0"
__all__ = ["__version__", "PROG"]

PROG = "schemadiff"
