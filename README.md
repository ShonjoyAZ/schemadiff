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

## Usage

```bash
schemadiff compare before.csv after.csv           # what changed
schemadiff compare before.sql after.sql --json    # for a pipeline
schemadiff compare a.jsonl b.jsonl --markdown     # for a pull request
schemadiff infer events.jsonl                     # what does this file look like?
schemadiff infer --types                          # the type lattice
schemadiff suggest before.sql after.sql           # runnable migration
schemadiff suggest before.csv after.csv --dialect mysql --format both
```

### A real comparison

```
$ schemadiff compare tests/data/customers_before.csv tests/data/customers_after.csv
schemadiff tests/data/customers_before.csv → tests/data/customers_after.csv
summary: 1 added, 1 removed, 2 retyped, 1 renamed

── table customers_before → customers_after ────────────────────────────────────────────────────────
Change     Column         Before           After              Note
─────────  ─────────────  ───────────────  ─────────────────  ─────────────────────────────
→ renamed  email_address  string NOT NULL  string NOT NULL    was email; similarity 0.51
~ retyped  age            int NOT NULL     float NOT NULL     integers became decimals
~ retyped  signup_date    date NOT NULL    datetime NOT NULL  dates gained a time component
+ added    loyalty_tier   —                string             nullable
- removed  fax            string           —                  nullable

exit code 1 — differences found
```

SQL input is compared table by table, since one file can hold a whole schema:

```
$ schemadiff compare tests/data/warehouse_before.sql tests/data/warehouse_after.sql
schemadiff tests/data/warehouse_before.sql → tests/data/warehouse_after.sql
summary: 3 added, 1 removed, 1 retyped, 1 renamed

── table customers ─────────────────────────────────────────────────────────────────────────────────
Change     Column        Before         After              Note
─────────  ────────────  ─────────────  ─────────────────  ─────────────────────────────
→ renamed  customer_id   int NOT NULL   int NOT NULL       was cust_id; similarity 0.73
~ retyped  created_at    date NOT NULL  datetime NOT NULL  dates gained a time component
+ added    loyalty_tier  —              string             nullable

── table orders ────────────────────────────────────────────────────────────────────────────────────
Change     Column    Before  After            Note
─────────  ────────  ──────  ───────────────  ────────────────────────────────
+ added    currency  —       string           nullable
+ added    status    —       string NOT NULL  NOT NULL: backfill before adding
- removed  notes     string  —                nullable

exit code 1 — differences found
```

### A real migration

```
$ schemadiff suggest tests/data/orders_before.csv tests/data/orders_after.csv --dialect postgres
-- schemadiff migration (postgres)
-- from: tests/data/orders_before.csv
-- to:   tests/data/orders_after.csv
-- summary: 1 added, 1 removed, 1 renamed

-- table orders_after: 1 added, 1 removed, 1 renamed
-- renamed customer_id -> cust_id
ALTER TABLE "orders_after" RENAME COLUMN "customer_id" TO "cust_id";
-- added status (needs a default before backfilling)
ALTER TABLE "orders_after" ADD COLUMN "status" TEXT NOT NULL;
-- removed notes (data will be lost)
ALTER TABLE "orders_after" DROP COLUMN "notes";

CSV header mapping (rewrite needed)
Action  Before       After
──────  ───────────  ──────────
rename  customer_id  cust_id
drop    notes        —
add     —            status
keep    order_id     order_id
keep    total        total
keep    currency     currency
keep    created_at   created_at
```

### Inference on its own

```
$ schemadiff infer tests/data/events_after.jsonl
schemadiff events_after
source: tests/data/events_after.jsonl
6 columns · 3 rows sampled

Column    Type      Nullable  Notes
────────  ────────  ────────  ────────────────
event_id  int       no        —
type      string    no        —
ts        datetime  no        —
user_id   int       no        —
device    string    yes       has empty values
payload   json      no        —
```

## The type lattice

Every value is reduced to one of eight types. Types are joined with a least
upper bound, so a column that holds `1` and `2.5` is `float`, and anything mixed
with free text becomes `string`.

| Type | Accepted values | Widens to |
| --- | --- | --- |
| `null` | empty cells, JSON `null` | every other type |
| `bool` | `true`/`false`/`yes`/`no`/`on`/`off` | `string` |
| `int` | `-7`, `42`, `1000000` | `float`, `string` |
| `float` | `1.5`, `2e3`, `-0.25` | `string` |
| `date` | `2026-02-11` | `datetime`, `string` |
| `datetime` | `2026-02-11T09:00:00Z` | `string` |
| `string` | anything else | `json` |
| `json` | JSON objects and arrays | — |

Join rules: `X + X = X`, `null + X = X`, `int + float = float`,
`date + datetime = datetime`, `json + X = json`, everything else is `string`.
SQL type names map into the lattice (`VARCHAR(255)` → `string`, `SERIAL` →
`int`, `NUMERIC(10, 2)` → `float`, `TIMESTAMP WITH TIME ZONE` → `datetime`,
`JSONB` → `json`), and an unknown SQL type falls back to `string`.

## The rename heuristic

A column that disappeared and a column that appeared are paired only when two
signals agree. For an old column `o` and a new column `n`:

```
name   = 0.45 × character + 0.30 × tokens + 0.15 × containment + 0.10 × prefix
score  = 0.60 × name + 0.40 × type_compatibility
```

- **character** — `1 − levenshtein(o, n) / max(len)` over lower-cased names;
- **tokens** — words split from snake_case, kebab-case and camelCase, matched
  fuzzily so `cust` counts as `customer` (0.7), scored over the longer side;
- **containment** — 1 when every word of one name has a match in the other;
- **prefix** — shared prefix length over the longer name;
- **type_compatibility** — `1.0` same type, `0.7` int↔float or date↔datetime,
  `0.35` anything involving `string`, `0.3` JSON, `0.1` otherwise.

A pairing is accepted when `score ≥ --rename-threshold` (default `0.62`) **and**
`name ≥ 0.40`, so compatible types alone never invent a rename. Pairs are taken
greedily, best score first, ties broken by name, which makes the result
independent of column order.

| old → new | name | result |
| --- | --- | --- |
| `cust_id` → `customer_id` | 0.73 | renamed |
| `user` → `user_id` | 0.61 | renamed |
| `email` → `email_address` | 0.51 | renamed |
| `fax` → `loyalty_tier` | 0.04 | added + removed |

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | identical — nothing to migrate, nothing to report |
| `1` | differences found — the report or migration was printed |
| `2` | error — unreadable file, unsupported format, bad argument |

`compare` and `suggest` both use this contract, so
`if schemadiff compare a.csv b.csv; then echo same; fi` works as expected.
`--json` output carries the same number in its `exit_code` field.

## Project structure

```
schemadiff/
├── schemadiff/
│   ├── __init__.py      package version and program name
│   ├── errors.py        exception hierarchy
│   ├── model.py         Column, Table and Schema dataclasses
│   ├── infer.py         type lattice and per-value inference
│   ├── sources.py       CSV, JSONL, SQL DDL and dict loaders
│   ├── similarity.py    name similarity for rename detection
│   ├── compare.py       diff engine and change classes
│   ├── migrate.py       SQL suggestions and CSV header mapping
│   ├── render.py        terminal, JSON and Markdown output
│   └── cli.py           compare, infer and suggest subcommands
├── tests/
│   ├── data/            two CSV pairs, two JSONL samples, two SQL schemas
│   └── test_*.py        one module per package module, plus test_cli.py
├── CHANGELOG.md
├── LICENSE
├── pyproject.toml
└── README.md
```

Loaders produce the same `Table`, the diff engine only knows `Table`, and the
renderers only know diffs and reports. That separation is why the whole thing is
testable without a database:

```bash
python3 -m unittest discover -s tests -t .
```

## License

MIT — see [LICENSE](LICENSE).
