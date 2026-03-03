"""End-to-end tests for the ``schemadiff`` command line."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from schemadiff import __version__

from .support import fixture, run_cli

CUSTOMERS = (fixture("customers_before.csv"), fixture("customers_after.csv"))
ORDERS = (fixture("orders_before.csv"), fixture("orders_after.csv"))
WAREHOUSE = (fixture("warehouse_before.sql"), fixture("warehouse_after.sql"))


