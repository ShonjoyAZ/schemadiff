# schemadiff

Compare two table schemas from CSV, JSONL or SQL DDL and get added, removed, retyped and renamed columns — with a migration hint.

[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Version](https://img.shields.io/badge/version-0.8.0-informational)](CHANGELOG.md)
[![Tests](https://img.shields.io/badge/tests-202%20passing-brightgreen)](tests/)

`schemadiff` answers the question you ask during every data migration: *what
exactly changed between these two files?* It infers types from a CSV header and
its values, from JSON Lines documents, or by parsing `CREATE TABLE` statements,
then classifies every difference and prints the SQL that would move you from one
shape to the other.

## Features

- **Three loaders, one model** — delimited text (`,` `\t` `|`), JSON Lines
  (documents are unioned), SQL DDL (tolerant parser) and Python dictionaries.
- **Type inference** — sampling per source, reduced to a small lattice of
  `null`, `bool`, `int`, `float`, `date`, `datetime`, `string`, `json`.
- **Four change classes** — `added`, `removed`, `retyped` and `renamed`, plus a
  nullability change that is reported as a retype of the column contract.
- **Rename detection** — a similarity heuristic over names and types, greedy and
  deterministic, with a configurable `--rename-threshold`.
- **Migration hints** — `ALTER TABLE … ADD/DROP/RENAME/TYPE` for PostgreSQL,
  MySQL and SQLite (which gets a table rebuild, since it cannot retype).
- **CSV header mapping** — rename, drop and append headers so an export matches
  the new schema.
- **Three outputs** — terminal tables, `--json` and `--markdown`, all width
  aware.
- **Exit codes you can script** — `0` identical, `1` differences, `2` error.

## Install

Requires Python 3.11+ (standard library only).

```bash
git clone https://github.com/ShonjoyAZ/schemadiff.git
cd schemadiff
python3 -m venv .venv && . .venv/bin/activate
pip install .
schemadiff --version
```

From a checkout, without installing:

```bash
PYTHONPATH=. python3 -m schemadiff.cli --version
```

