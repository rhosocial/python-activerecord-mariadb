# src/rhosocial/activerecord/backend/impl/mariadb/cli/partition.py
"""``partition`` subcommand: MariaDB's answers for the shared partition CLI.

The vocabulary, request construction, rendering and exit codes are owned by
``rhosocial.activerecord.backend.cli.partition``; this module supplies only
MariaDB's half: connection flags from :mod:`.connection`, a
:class:`~rhosocial.activerecord.backend.impl.mariadb.backend.MariaDBBackend`
factory, a table resolver and the MariaDB expression/value classes.

Two namespaces meet here and it is worth saying how they are reconciled.
MariaDB has exactly one namespace level, the *database*, which the expression
tree calls ``catalog_name`` (see ``Table`` rendering). The introspection API,
on the other hand, takes that same database as its ``schema`` argument. So
``--table db.tbl`` puts ``db`` in the slot each verb actually reads: the
catalog for verbs that render DDL (``plan``/``apply``/``reorganize``), the
schema for verbs that only read metadata (``list``/``status``). ``--schema``
is refused rather than aliased, because MariaDB has no inner schema to name.

``--definition``/``--target`` carry a small value grammar on top of
``NAME=VALUE``:

* ``NAME=VALUE`` -- one ``VALUES LESS THAN`` bound;
* ``NAME=LT:V1,V2`` -- a multi-column ``VALUES LESS THAN`` bound;
* ``NAME=IN:V1,V2`` -- a ``VALUES IN`` list;
* ``MAXVALUE`` -- the ``MAXVALUE`` boundary token anywhere a value goes.

A token is read as an integer, then a decimal, then a string; quote it
(``'007'``) to keep a numeric-looking string a string.
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from typing import Any, Optional, TextIO

from rhosocial.activerecord.backend.cli import partition as partition_cli
from rhosocial.activerecord.backend.cli.partition import (
    EXIT_ACTION,
    EXIT_EXECUTION,
    EXIT_USAGE,
)
from rhosocial.activerecord.backend.errors import ConnectionError, QueryError
from rhosocial.activerecord.backend.expression import Column
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    PartitionDefinitionExpression,
)
from rhosocial.activerecord.backend.suggestion.definitions import (
    PartitionStrategy,
    PartitionSubpartition,
)

from ..backend import MariaDBBackend
from ..expression.operators.partition import MariaDBReorganizePartitionExpression
from ..expression.query_parts.partition import (
    MariaDBPartitionMaxValue,
    MariaDBPartitionValue,
)
from .connection import add_connection_args, create_backend

#: The two prefixes ``NAME=VALUE`` accepts before the value list.
_BOUND_PREFIXES = ("IN", "LT")

#: The strategy words MariaDB spells, used only to report a bad subpartition
#: strategy before the formatter would.
_SUBPARTITION_STRATEGIES = (
    "HASH",
    "KEY",
    "LINEAR HASH",
    "LINEAR KEY",
)


def _table_label(table: Any) -> str:
    """Return the dotted label of a table expression."""
    parts = [
        getattr(table, "catalog_name", None),
        getattr(table, "schema_name", None),
        getattr(table, "name", None),
    ]
    return ".".join(str(part) for part in parts if part)


def _split_table(text: str) -> tuple[Optional[str], str]:
    """Split ``[database.]table`` into its two parts.

    Raises:
        ValueError: the name is empty or carries more than one qualifier.
    """
    parts = text.split(".")
    if any(not part.strip() for part in parts):
        raise ValueError(f"table name {text!r} has an empty part")
    if len(parts) == 1:
        return None, parts[0]
    if len(parts) == 2:
        return parts[0], parts[1]
    raise ValueError(
        f"table name {text!r} has {len(parts)} parts; MariaDB names a table "
        f"with at most one qualifier (database.table)"
    )


def _parse_literal(dialect: Any, token: str) -> Any:
    """Read one value token as a MariaDB partition value or ``MAXVALUE``.

    The reading order is integer, decimal, then string, so ``100`` is a number
    and ``2024-01-01`` is quoted text. A token wrapped in matching quotes is
    always a string, which is how a numeric-looking string stays a string.
    """
    text = token.strip()
    if not text:
        raise ValueError("empty partition value")
    if text.upper() == "MAXVALUE":
        return MariaDBPartitionMaxValue(dialect)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return MariaDBPartitionValue(dialect, text[1:-1])
    try:
        return MariaDBPartitionValue(dialect, int(text))
    except ValueError:
        pass
    try:
        number = Decimal(text)
    except InvalidOperation:
        number = None
    if number is not None:
        if not number.is_finite():
            raise ValueError(f"partition value is not finite: {text!r}")
        return MariaDBPartitionValue(dialect, number)
    return MariaDBPartitionValue(dialect, text)


class MariaDBPartitionCliAdapter:
    """MariaDB's half of the shared partition CLI."""

    def add_connection_args(self, parser: argparse.ArgumentParser) -> None:
        """Add MariaDB's connection flags to *parser*."""
        add_connection_args(parser)

    def open_backend(self, args: argparse.Namespace) -> MariaDBBackend:
        """Return a connected MariaDB backend for *args*."""
        return create_backend(args)

    def resolve_table(self, backend: MariaDBBackend, args: argparse.Namespace) -> Table:
        """Return the ``Table`` the command acts on.

        The database qualifier is placed in the slot the verb reads: the
        catalog for SQL-rendering verbs, the schema for metadata-only verbs.
        """
        dialect = backend.dialect
        catalog, name = _split_table(args.table)
        override = getattr(args, "catalog", None)
        if override:
            if catalog and catalog != override:
                raise ValueError(
                    f"table {args.table!r} names database {catalog!r} but "
                    f"--catalog names {override!r}"
                )
            catalog = override
        if getattr(args, "schema", None):
            raise ValueError(
                "MariaDB has one namespace level, the database, and no inner "
                "schema; qualify the table or pass --catalog instead of --schema"
            )
        if getattr(args, "partition_command", None) in ("list", "status"):
            return Table(dialect, name, schema_name=catalog)
        return Table(dialect, name, catalog_name=catalog)

    def make_definition(self, dialect: Any, text: str) -> PartitionDefinitionExpression:
        """Turn ``NAME=VALUE`` into a MariaDB partition definition node.

        ``VALUE`` is one bound, a comma-separated bound list after ``LT:``, or
        an ``IN:`` value list (see the module docstring).
        """
        name, separator, raw = text.partition("=")
        name = name.strip()
        if not separator or not name:
            raise ValueError(f"partition definition must be NAME=VALUE, got {text!r}")
        raw = raw.strip()
        kind = "less_than"
        prefix, colon, rest = raw.partition(":")
        if colon and prefix.strip().upper() in _BOUND_PREFIXES:
            kind = "in_values" if prefix.strip().upper() == "IN" else "less_than"
            raw = rest
        values = tuple(_parse_literal(dialect, token) for token in raw.split(","))
        if kind == "in_values":
            return PartitionDefinitionExpression(dialect, name, in_values=values)
        return PartitionDefinitionExpression(dialect, name, less_than=values)

    def make_subpartition(self, dialect: Any, text: str) -> Optional[PartitionSubpartition]:
        """Turn ``STRATEGY:KEYS:COUNT`` into a ``PartitionSubpartition``.

        ``KEYS`` is a comma-separated column list (empty is legal for ``KEY``),
        and ``COUNT`` may be empty. The declaration is collected, not judged:
        whether MariaDB can spell the strategy is answered by the formatter.
        """
        if not text:
            return None
        parts = text.split(":")
        if len(parts) != 3:
            raise ValueError(f"subpartition must be STRATEGY:KEYS:COUNT, got {text!r}")
        strategy_word, keys_text, count_text = parts
        strategy_word = " ".join(strategy_word.strip().upper().split())
        if strategy_word not in _SUBPARTITION_STRATEGIES:
            raise ValueError(
                f"unknown subpartition strategy {strategy_word!r}; "
                f"expected one of {', '.join(_SUBPARTITION_STRATEGIES)}"
            )
        keys = tuple(Column(dialect, key.strip()) for key in keys_text.split(",") if key.strip())
        count = None
        if count_text.strip():
            try:
                count = int(count_text)
            except ValueError:
                raise ValueError(
                    f"subpartition count must be an integer, got {count_text!r}"
                ) from None
            if count <= 0:
                raise ValueError(f"subpartition count must be positive, got {count}")
        return PartitionSubpartition(
            strategy=PartitionStrategy(strategy_word),
            keys=keys,
            count=count,
        )


_ADAPTER = MariaDBPartitionCliAdapter()


def _register_extra(verbs: Any, adapter: MariaDBPartitionCliAdapter) -> None:
    """Add MariaDB-only verbs under the shared ``partition`` group.

    ``reorganize`` is the one MariaDB mechanism outside the shared vocabulary
    that has a real expression class here
    (:class:`MariaDBReorganizePartitionExpression`). The other vendor
    mechanisms (exchange, coalesce, remove) already serve shared operations.
    """
    parser = verbs.add_parser(
        "reorganize",
        help="MariaDB-only: REORGANIZE PARTITION ... INTO",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("--table", required=True, help="Table name, optionally qualified")
    parser.add_argument("--catalog", default=None, help="Database override")
    parser.add_argument(
        "--name",
        action="append",
        default=[],
        required=True,
        help="Partition to reorganize; repeat for several",
    )
    parser.add_argument(
        "--definition",
        action="append",
        default=[],
        required=True,
        help="NAME=VALUE replacement definition; repeat for several",
    )
    parser.add_argument("--format", choices=("table", "json"), default="table")
    parser.add_argument("--yes", action="store_true", help="Confirm execution")
    adapter.add_connection_args(parser)


def create_parser(subparsers: Any) -> None:
    """Register the ``partition`` command group on *subparsers*."""
    partition_cli.register(subparsers, _ADAPTER, extra=_register_extra)


def _run_reorganize(
    args: argparse.Namespace,
    adapter: MariaDBPartitionCliAdapter,
    out: TextIO = sys.stdout,
) -> int:
    """Render (and, with ``--yes``, execute) one ``REORGANIZE PARTITION``."""
    backend = adapter.open_backend(args)
    try:
        dialect = backend.dialect
        try:
            backend.introspect_and_adapt()
            dialect = backend.dialect
        except Exception:  # noqa: BLE001 -- an unadapted dialect still answers
            pass
        table = adapter.resolve_table(backend, args)
        into = tuple(adapter.make_definition(dialect, item) for item in args.definition)
        partition = args.name[0] if len(args.name) == 1 else tuple(args.name)
        expression = MariaDBReorganizePartitionExpression(dialect, table, partition, into)
        sql, params = expression.to_sql()
        payload = {
            "operation": "reorganize",
            "table": _table_label(table),
            "sql": {"sql": sql, "params": list(params)},
            "applied": False,
        }
        if args.yes:
            try:
                backend.execute(sql, params)
            except Exception as error:  # noqa: BLE001 -- reported as the CLI's own failure
                print(f"execution failed: {error}", file=out)
                return EXIT_EXECUTION
            payload["applied"] = True
        if args.format == "json":
            print(json.dumps(payload, indent=2), file=out)
            return EXIT_ACTION if args.yes else EXIT_USAGE
        print(f"reorganize: {_table_label(table)}", file=out)
        print(f"  SQL: {sql}", file=out)
        if params:
            print(f"  params: {tuple(params)}", file=out)
        if not args.yes:
            print("not applied: pass --yes to execute the statement", file=out)
            return EXIT_USAGE
        print("applied: 1 statement", file=out)
        return EXIT_ACTION
    finally:
        backend.disconnect()


def handle(args: argparse.Namespace) -> None:
    """Handle one ``partition`` invocation and exit with its code."""
    try:
        if getattr(args, "is_async", False):
            print(
                "Error: partition is a synchronous command; --async is not supported",
                file=sys.stderr,
            )
            sys.exit(2)
        if args.partition_command == "reorganize":
            code = _run_reorganize(args, _ADAPTER)
        else:
            code = partition_cli.run(args, _ADAPTER)
    except ConnectionError as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    except QueryError as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(2)
    sys.exit(code)


__all__ = [
    "MariaDBPartitionCliAdapter",
    "create_parser",
    "handle",
]
