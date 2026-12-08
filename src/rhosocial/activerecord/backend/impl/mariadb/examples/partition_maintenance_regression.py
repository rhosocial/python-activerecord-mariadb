# src/rhosocial/activerecord/backend/impl/mariadb/examples/partition_maintenance_regression.py
"""Live regression walkthrough for MariaDB's partition-maintenance suggestions.

This example is also an operational check: it connects to a disposable MariaDB
database, reads the live partition catalogue, asks every partition suggestion
MariaDB implements, and shows the decision each one returns -- the expression
chain to run, the alternatives named by a refusal, or the structural absence of
a decision point.

Run it against a scratch database (the table names below are created and always
removed by ``--apply``)::

    MARIADB_HOST=127.0.0.1 MARIADB_PORT=3306 MARIADB_DATABASE=ar_demo \
    MARIADB_USER=root MARIADB_PASSWORD=secret \
    python -m rhosocial.activerecord.backend.impl.mariadb.examples.partition_maintenance_regression

The default is a dry run: it connects, reads the catalogue, prints each
suggestion's decision and SQL, and executes no DDL. Pass ``--apply`` to create
the scratch tables, execute every valued chain the server supports, and read the
catalogue back after each step. The scratch tables are dropped in either mode.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Iterable, List, Optional, Sequence, Tuple

from rhosocial.activerecord.backend.expression import (
    Column,
    ColumnConstraint,
    ColumnDefinition,
    ColumnNotNullConstraint,
    CreateTableStatement,
    DropTableStatement,
    IndexDefinition,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import PartitionDefinitionExpression
from rhosocial.activerecord.backend.expression.types import BigIntType, DateType, VarCharType
from rhosocial.activerecord.backend.impl.mariadb.backend import MariaDBBackend
from rhosocial.activerecord.backend.impl.mariadb.config import MariaDBConnectionConfig
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBPartitionByRangeColumns,
    MariaDBPartitionValue,
)
from rhosocial.activerecord.backend.suggestion import (
    CreateTableRequest,
    DropTableRequest,
    PartitionProperty,
    PartitionRequest,
    PartitionStrategy,
    SuggestionAnswerStatus,
    SuggestionValueState,
)

#: The scratch tables this walkthrough owns; both are dropped at the end.
SCRATCH_TABLE = "ar_partition_regression"
STAGING_TABLE = "ar_partition_regression_stage"
PARTITION_COLUMN = "created_at"

STRATEGY = PartitionStrategy.RANGE_COLUMNS

#: operation -> (suggestion protocol method, capability probe).
#: ``build`` and ``table_drop`` are table-lifecycle intents and have no
#: maintenance probe of their own.
OPERATIONS: Tuple[Tuple[str, str, Optional[str]], ...] = (
    ("build", "suggest_partition_build", None),
    ("add", "suggest_partition_add", "supports_add_partition"),
    ("split", "suggest_partition_split", "supports_split_partition"),
    ("merge", "suggest_partition_merge", "supports_merge_partition"),
    ("exchange", "suggest_partition_exchange", "supports_exchange_partition"),
    ("truncate", "suggest_partition_truncate", "supports_truncate_partition"),
    ("analyze", "suggest_partition_analyze", "supports_analyze_partition"),
    ("check", "suggest_partition_check", "supports_check_partition"),
    ("optimize", "suggest_partition_optimize", "supports_optimize_partition"),
    ("rebuild", "suggest_partition_rebuild", "supports_rebuild_partition"),
    ("repair", "suggest_partition_repair", "supports_repair_partition"),
    ("coalesce", "suggest_partition_coalesce", "supports_coalesce_partition"),
    ("retention", "suggest_partition_retention", None),
    ("drop", "suggest_partition_drop", "supports_drop_partition"),
    ("remove_partitioning", "suggest_partition_remove_partitioning", "supports_remove_partitioning"),
    ("table_drop", "suggest_partition_table_drop", None),
)


@dataclass
class Step:
    """One operation asked against the live scratch table."""

    operation: str
    method: str
    probe: Optional[str]
    request: Any
    executable: bool = True
    note: str = ""


@dataclass
class Summary:
    """What the walkthrough observed, one count per decision state."""

    valued: int = 0
    refused: int = 0
    absent: int = 0
    unimplemented: int = 0
    executed: int = 0
    skipped: int = 0
    failures: List[str] = field(default_factory=list)


def _definition(dialect, name: str, upper: str) -> PartitionDefinitionExpression:
    """One RANGE COLUMNS partition bounded by a date literal."""
    return PartitionDefinitionExpression(
        dialect,
        name=name,
        less_than=[MariaDBPartitionValue(dialect, upper)],
    )


def _create_partitioned_table(dialect) -> CreateTableStatement:
    return CreateTableStatement(
        dialect=dialect,
        table=Table(dialect, SCRATCH_TABLE),
        columns=[
            ColumnDefinition(
                dialect,
                "id",
                BigIntType(dialect),
                constraints=[
                    ColumnConstraint(dialect, branch=ColumnNotNullConstraint(dialect))
                ],
            ),
            ColumnDefinition(
                dialect,
                PARTITION_COLUMN,
                DateType(dialect),
                constraints=[
                    ColumnConstraint(dialect, branch=ColumnNotNullConstraint(dialect))
                ],
            ),
            ColumnDefinition(dialect, "payload", VarCharType(dialect, 255)),
        ],
        indexes=[IndexDefinition(dialect, name="idx_created_at", columns=[PARTITION_COLUMN])],
        partition=MariaDBPartitionByRangeColumns(
            dialect=dialect,
            keys=[Column(dialect, PARTITION_COLUMN)],
            partitions=[
                _definition(dialect, "p2026_01", "2026-02-01"),
                _definition(dialect, "p2026_02", "2026-03-01"),
            ],
        ),
        if_not_exists=True,
    )


def _create_staging_table(dialect) -> CreateTableStatement:
    return CreateTableStatement(
        dialect=dialect,
        table=Table(dialect, STAGING_TABLE),
        columns=[
            ColumnDefinition(
                dialect,
                "id",
                BigIntType(dialect),
                constraints=[
                    ColumnConstraint(dialect, branch=ColumnNotNullConstraint(dialect))
                ],
            ),
            ColumnDefinition(
                dialect,
                PARTITION_COLUMN,
                DateType(dialect),
                constraints=[
                    ColumnConstraint(dialect, branch=ColumnNotNullConstraint(dialect))
                ],
            ),
            ColumnDefinition(dialect, "payload", VarCharType(dialect, 255)),
        ],
        if_not_exists=True,
    )


def _live_names(backend, schema: str) -> List[str]:
    """The scratch table's partition names, read through the public catalogue."""
    backend.introspector.clear_cache()
    state = backend.introspector.get_partition_state(SCRATCH_TABLE, schema=schema)
    return [bound.name for bound in state.bounds]


def _steps(dialect, table: Table, names: Sequence[str]) -> List[Step]:
    """Ask every maintenance intent once, using the live partition names."""
    first = names[0] if names else "p2026_01"
    last = names[-1] if names else "p2026_02"
    second = names[1] if len(names) > 1 else last
    next_upper = "2026-05-01"

    requests = {
        "build": PartitionRequest.for_build(
            STRATEGY,
            keys=[Column(dialect, PARTITION_COLUMN)],
            definitions=[
                _definition(dialect, "p2026_01", "2026-02-01"),
                _definition(dialect, "p2026_02", "2026-03-01"),
            ],
            requested=(
                PartitionProperty.STRATEGY,
                PartitionProperty.KEYS,
                PartitionProperty.DEFINITIONS,
            ),
        ),
        "add": PartitionRequest.for_add(
            STRATEGY,
            table=table,
            definitions=[_definition(dialect, "p2026_03", next_upper)],
        ),
        "split": PartitionRequest.for_split(
            STRATEGY,
            table=table,
            source=second,
            target=[
                _definition(dialect, "p2026_02a", "2026-02-15"),
                _definition(dialect, "p2026_02b", "2026-03-01"),
            ],
        ),
        "merge": PartitionRequest.for_merge(STRATEGY, table=table, names=(first, second)),
        "exchange": PartitionRequest.for_exchange(
            STRATEGY,
            table=table,
            names=(first,),
            target=(Table(dialect, STAGING_TABLE),),
        ),
        "truncate": PartitionRequest.for_truncate(STRATEGY, table=table, names=(last,)),
        "analyze": PartitionRequest.for_analyze(STRATEGY, table=table, names=(first,)),
        "check": PartitionRequest.for_check(STRATEGY, table=table, names=(first,)),
        "optimize": PartitionRequest.for_optimize(STRATEGY, table=table, names=(first,)),
        "rebuild": PartitionRequest.for_rebuild(STRATEGY, table=table, names=(first,)),
        "repair": PartitionRequest.for_repair(STRATEGY, table=table, names=(first,)),
        "coalesce": PartitionRequest.for_coalesce(STRATEGY, table=table, count=1),
        "retention": PartitionRequest.for_retention(
            STRATEGY,
            table=table,
            cutoff="2026-02-01",
            definitions=[
                _definition(dialect, "p2026_01", "2026-02-01"),
                _definition(dialect, "p2026_02", "2026-03-01"),
            ],
        ),
        "drop": PartitionRequest.for_drop(STRATEGY, table=table, names=(last,)),
        "remove_partitioning": PartitionRequest.for_remove_partitioning(
            STRATEGY, table=table
        ),
        "table_drop": PartitionRequest.for_table_drop(STRATEGY, table=table),
    }
    steps: List[Step] = []
    for operation, method, probe in OPERATIONS:
        steps.append(
            Step(
                operation=operation,
                method=method,
                probe=probe,
                request=requests[operation],
                # ``build`` answers a CREATE TABLE clause, not a standalone
                # statement; ``table_drop`` is the final cleanup.
                executable=operation not in ("build",),
                note="final cleanup" if operation == "table_drop" else "",
            )
        )
    return steps


def _print_answer(step: Step, answer: Any) -> str:
    """Print one decision and return the state word for the summary."""
    state = answer.state.value
    status = answer.status.value
    print(f"\n[{step.operation}] {step.method} -> {status} / {state}")
    if answer.operations:
        for operation in answer.operations:
            sql, params = operation.to_sql()
            print(f"    SQL: {sql}")
            if params:
                print(f"    params: {tuple(params)}")
    if answer.alternatives:
        print("    alternatives: " + ", ".join(item.value for item in answer.alternatives))
    for report in answer.property_reports:
        mark = "honoured" if report.honoured else "refused"
        reason = f" -- {report.reason}" if report.reason else ""
        print(f"    property {report.name.value}: {mark}{reason}")
    return state


def _apply(backend, step: Step, answer: Any, schema: str, summary: Summary) -> None:
    """Execute a valued chain on the scratch table and read the catalogue back."""
    if step.operation == "table_drop":
        backend.execute(*answer.operations[0].to_sql())
        summary.executed += 1
        print("    applied: scratch table dropped")
        return
    for operation in answer.operations:
        backend.execute(*operation.to_sql())
    summary.executed += 1
    names = _live_names(backend, schema)
    print(f"    applied; catalogue now: {names or '<no partitions>'}")


def _run(backend, dialect, steps: Iterable[Step], apply: bool, schema: str) -> Summary:
    summary = Summary()
    for step in steps:
        method = getattr(dialect, step.method, None)
        if method is None:
            summary.unimplemented += 1
            print(f"\n[{step.operation}] {step.method} -> structurally absent")
            continue
        capable = True
        if step.probe is not None:
            probe = getattr(dialect, step.probe, None)
            capable = bool(probe()) if probe is not None else False
            print(f"\n[{step.operation}] probe {step.probe} -> {capable}")
        answer = method(step.request)
        state = _print_answer(step, answer)
        if state == SuggestionValueState.VALUED.value:
            summary.valued += 1
        elif answer.status is SuggestionAnswerStatus.REFUSED:
            summary.refused += 1
        else:
            summary.absent += 1
        if not apply or not step.executable:
            summary.skipped += 1
            continue
        if state != SuggestionValueState.VALUED.value or not capable:
            summary.skipped += 1
            continue
        try:
            _apply(backend, step, answer, schema, summary)
        except Exception as error:  # noqa: BLE001 -- the walkthrough reports, not hides
            summary.failures.append(f"{step.operation}: {error}")
            print(f"    FAILED: {error}")
    return summary


def _run_table_lifecycle(backend, dialect, apply: bool) -> None:
    """Show the CREATE TABLE / DROP TABLE suggestion pair on the staging table."""
    print("\n[table lifecycle]")
    created = dialect.suggest_create_table(
        CreateTableRequest(
            table=Table(dialect, STAGING_TABLE), requested=(PartitionProperty.TABLE,)
        )
    )
    print(
        f"  suggest_create_table -> {created.status.value} / {created.state.value} "
        f"(inline={created.inline}, transactional_ddl={created.transactional_ddl})"
    )
    dropped = dialect.suggest_drop_table(
        DropTableRequest(
            table=Table(dialect, STAGING_TABLE), requested=(PartitionProperty.TABLE,)
        )
    )
    statement = dropped.statements[0].to_sql()[0] if dropped.statements else "<none>"
    print(f"  suggest_drop_table -> {dropped.status.value} / {dropped.state.value}: {statement}")
    if apply and dropped.state is SuggestionValueState.VALUED:
        backend.execute(*dropped.statements[0].to_sql())
        print("  applied: staging table dropped")


def _config_from_environment() -> MariaDBConnectionConfig:
    return MariaDBConnectionConfig(
        host=os.getenv("MARIADB_HOST", "127.0.0.1"),
        port=int(os.getenv("MARIADB_PORT", "3306")),
        database=os.getenv("MARIADB_DATABASE", "ar_partition_regression"),
        username=os.getenv("MARIADB_USER", "root"),
        password=os.getenv("MARIADB_PASSWORD", ""),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--apply",
        action="store_true",
        help="create the scratch tables and execute every valued, supported chain",
    )
    args = parser.parse_args(argv)

    config = _config_from_environment()
    backend = MariaDBBackend(connection_config=config)
    try:
        backend.connect()
    except Exception as error:  # noqa: BLE001 -- a live database is required
        print(f"cannot connect to MariaDB at {config.host}:{config.port}: {error}", file=sys.stderr)
        print("set MARIADB_HOST / MARIADB_PORT / MARIADB_DATABASE / MARIADB_USER / MARIADB_PASSWORD", file=sys.stderr)
        return 2

    dialect = backend.dialect
    schema = config.database or ""
    print(f"connected: {config.host}:{config.port} database={schema}")
    print(f"dialect: {dialect.name} version={getattr(dialect, 'version', None)}")
    print(f"mode: {'apply' if args.apply else 'dry run'}")
    print(f"table partitioning: {dialect.supports_table_partitioning()}")

    try:
        if args.apply:
            backend.execute(*_create_staging_table(dialect).to_sql())
            backend.execute(*_create_partitioned_table(dialect).to_sql())
            backend.introspector.clear_cache()
        else:
            print(
                "dry run: the scratch table is not created; suggestions are asked "
                "with the planned partition layout"
            )
        names = _live_names(backend, schema) if args.apply else ["p2026_01", "p2026_02"]
        print(f"live partitions: {names or '<none>'}")
        table = Table(dialect, SCRATCH_TABLE)
        summary = _run(backend, dialect, _steps(dialect, table, names), args.apply, schema)
        _run_table_lifecycle(backend, dialect, args.apply)
    finally:
        if args.apply:
            backend.execute(
                *DropTableStatement(
                    dialect, Table(dialect, SCRATCH_TABLE), if_exists=True
                ).to_sql()
            )
            backend.execute(
                *DropTableStatement(
                    dialect, Table(dialect, STAGING_TABLE), if_exists=True
                ).to_sql()
            )
        backend.disconnect()

    print("\nsummary")
    print(f"  valued={summary.valued} refused={summary.refused} absent={summary.absent}")
    print(f"  executed={summary.executed} skipped={summary.skipped} unimplemented={summary.unimplemented}")
    for failure in summary.failures:
        print(f"  failure: {failure}")
    return 1 if summary.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
