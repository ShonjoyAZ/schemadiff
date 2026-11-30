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


def build_parser() -> argparse.ArgumentParser:
    """Build the parser with every subcommand attached."""
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Compare table schemas from CSV, JSONL or SQL DDL and suggest a migration.",
        epilog="Example: schemadiff compare before.sql after.sql --json",
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    compare = subparsers.add_parser("compare", help="compare two schemas")
    compare.add_argument("before", help="baseline file (.csv, .tsv, .jsonl, .sql)")
    compare.add_argument("after", help="new file of the same kind")
    compare.add_argument("--json", action="store_true", help="emit JSON")
    compare.add_argument("--markdown", action="store_true", help="emit a Markdown table")
    compare.add_argument(
        "--rename-threshold",
        type=float,
        default=DEFAULT_RENAME_THRESHOLD,
        metavar="F",
        help=f"similarity needed to call a pairing a rename (default {DEFAULT_RENAME_THRESHOLD})",
    )
    compare.add_argument("--no-renames", action="store_true", help="report renames as add + remove")
    compare.add_argument("--sample", type=int, metavar="N", help="infer from at most N rows")
    compare.add_argument("--width", type=int, metavar="N", help="render width")
    compare.add_argument("--no-color", action="store_true", help="disable ANSI colour")
    compare.set_defaults(func=command_compare)

    infer = subparsers.add_parser("infer", help="show the schema schemadiff infers")
    infer.add_argument("path", nargs="?", help="file to inspect")
    infer.add_argument("--json", action="store_true", help="emit JSON")
    infer.add_argument("--types", action="store_true", help="print the type lattice instead")
    infer.add_argument("--table", metavar="NAME", help="table name to show from a multi-table file")
    infer.add_argument("--sample", type=int, metavar="N", help="infer from at most N rows")
    infer.add_argument("--width", type=int, metavar="N", help="render width")
    infer.add_argument("--no-color", action="store_true", help="disable ANSI colour")
    infer.set_defaults(func=command_infer)

    suggest = subparsers.add_parser("suggest", help="generate SQL and a CSV header mapping")
    suggest.add_argument("before", help="baseline file")
    suggest.add_argument("after", help="new file of the same kind")
    suggest.add_argument(
        "--dialect",
        choices=DIALECTS,
        default="postgres",
        help="SQL dialect for the migration (default postgres)",
    )
    suggest.add_argument(
        "--format",
        choices=("sql", "csv", "both"),
        default=None,
        help="what to emit (default: sql for SQL inputs, both otherwise)",
    )
    suggest.add_argument(
        "--rename-threshold",
        type=float,
        default=DEFAULT_RENAME_THRESHOLD,
        metavar="F",
        help="similarity needed to call a pairing a rename",
    )
    suggest.add_argument("--no-renames", action="store_true", help="ignore rename detection")
    suggest.add_argument("--sample", type=int, metavar="N", help="infer from at most N rows")
    suggest.add_argument("--width", type=int, metavar="N", help="render width")
    suggest.add_argument("--no-color", action="store_true", help="disable ANSI colour")
    suggest.set_defaults(func=command_suggest)

    return parser


def _style(args: argparse.Namespace) -> Style:
    return Style(enabled=not args.no_color and sys.stdout.isatty())


def _width(args: argparse.Namespace) -> int:
    return resolve_width(getattr(args, "width", None))


def _sampled(path: str, sample: int | None) -> Schema:
    return load_schema(Path(path), sample=sample)


def _report(args: argparse.Namespace):
    if args.sample is not None and args.sample <= 0:
        raise SchemaError("--sample must be positive")
    left = _sampled(args.before, args.sample)
    right = _sampled(args.after, args.sample)
    return diff_schemas(
        left,
        right,
        rename_threshold=args.rename_threshold,
        detect_renames=not args.no_renames,
    )


def command_compare(args: argparse.Namespace) -> int:
    """``schemadiff compare`` - the diff, in three formats."""
    report = _report(args)
    if args.json:
        print(render_json(report))
    elif args.markdown:
        print(render_markdown(report))
    else:
        print(render_report(report, width=_width(args), style=_style(args)))
    return report.exit_code


def command_infer(args: argparse.Namespace) -> int:
    """``schemadiff infer`` - the schema behind one file."""
    style = _style(args)
    width = _width(args)
    if args.types:
        print(render_type_lattice(type_table(), width=width, style=style))
        return EXIT_IDENTICAL
    if not args.path:
        raise SchemaError("infer needs a file path (or --types)")
    if args.sample is not None and args.sample <= 0:
        raise SchemaError("--sample must be positive")
    schema = load_schema(Path(args.path), sample=args.sample)
    if args.table:
        chosen = schema.table(args.table)
        if chosen is None:
            raise SchemaError(
                f"{args.path} has no table {args.table!r}: found {', '.join(schema.names)}"
            )
        tables = [chosen]
    else:
        tables = list(schema.tables)
    if args.json:
        print(json.dumps(schema.to_dict(), indent=2, sort_keys=False))
        return EXIT_IDENTICAL
    for index, table in enumerate(tables):
        if index:
            print()
        print(render_inferred(table, width=width, style=style))
    return EXIT_IDENTICAL


def command_suggest(args: argparse.Namespace) -> int:
    """``schemadiff suggest`` - runnable migration hints."""
    report = _report(args)
    style = _style(args)
    width = _width(args)
    both_sql = Path(args.before).suffix.lower() in (".sql", ".ddl") and Path(
        args.after
    ).suffix.lower() in (".sql", ".ddl")
    chosen_format = args.format or ("sql" if both_sql else "both")
    if chosen_format in ("sql", "both"):
        print(migration_script(report, dialect=args.dialect), end="")
    if chosen_format == "both":
        print()
    if chosen_format in ("csv", "both"):
        mapping = header_mapping(report)
        print(style.dim(f"CSV header mapping ({'unchanged' if mapping.empty else 'rewrite needed'})"))
        print(render_headers(mapping, width=width, style=style))
    return report.exit_code


def main(argv: list[str] | None = None) -> int:
    """Entry point used by the console script and ``python -m schemadiff.cli``."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_ERROR
    try:
        return int(args.func(args))
    except (SchemaError, OSError, ValueError) as exc:
        print(f"{PROG}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except BrokenPipeError:  # pragma: no cover - piping into head
        return EXIT_IDENTICAL
    except KeyboardInterrupt:  # pragma: no cover - interactive
        return EXIT_ERROR


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
