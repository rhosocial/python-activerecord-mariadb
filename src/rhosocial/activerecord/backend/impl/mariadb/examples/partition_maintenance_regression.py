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
catalogue back after each step. The table-lifecycle section prints the full
CREATE/DROP TABLE plan (steps, failure policy, advisories, sequence
dispositions) and, with ``--apply``, executes the DROP chain even though it is
non-transactional. The scratch tables are dropped in either mode.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from rhosocial.activerecord.backend.expression import (
    Column,
    DropTableStatement,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import PartitionDefinitionExpression
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    CommentShape,
    ConstraintKind,
    ConstraintShape,
    CreateTableRequest,
    DropTableRequest,
    GeneratedKeyPreference,
    GeneratedKeyRequest,
    IndexShape,
    PartitionAddRequest,
    PartitionAnalyzeRequest,
    PartitionBuildRequest,
    PartitionCheckRequest,
    PartitionCoalesceRequest,
    PartitionDropRequest,
    PartitionExchangeRequest,
    PartitionMergeRequest,
    PartitionOptimizeRequest,
    PartitionProperty,
    PartitionRebuildRequest,
    PartitionRemovePartitioningRequest,
    PartitionRepairRequest,
    PartitionRetentionRequest,
    PartitionSplitRequest,
    PartitionStrategy,
    PartitionTableDropRequest,
    PartitionTruncateRequest,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableStepRole,
)
from rhosocial.activerecord.backend.suggestion.definitions import CreateTableSuggestion
from rhosocial.activerecord.backend.suggestion.protocols import (
    PartitionAddSuggestionSupport,
    PartitionAnalyzeSuggestionSupport,
    PartitionBuildSuggestionSupport,
    PartitionCheckSuggestionSupport,
    PartitionCoalesceSuggestionSupport,
    PartitionDropSuggestionSupport,
    PartitionExchangeSuggestionSupport,
    PartitionMergeSuggestionSupport,
    PartitionOptimizeSuggestionSupport,
    PartitionRebuildSuggestionSupport,
    PartitionRemovePartitioningSuggestionSupport,
    PartitionRepairSuggestionSupport,
    PartitionRetentionSuggestionSupport,
    PartitionSplitSuggestionSupport,
    PartitionTableDropSuggestionSupport,
    PartitionTruncateSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.mariadb.backend import MariaDBBackend
from rhosocial.activerecord.backend.impl.mariadb.config import MariaDBConnectionConfig
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBPartitionValue,
)

#: The scratch tables this walkthrough owns; all are dropped at the end.
SCRATCH_TABLE = "ar_partition_regression"
STAGING_TABLE = "ar_partition_regression_stage"
CHILD_TABLE = "ar_partition_regression_child"
OWNED_SEQUENCE = "ar_partition_regression_id_seq"
EXTERNAL_SEQUENCE = "ar_partition_regression_audit_seq"
PARTITION_COLUMN = "created_at"

STRATEGY = PartitionStrategy.RANGE_COLUMNS

#: operation -> (suggestion protocol method, capability probe).
#: ``partition_build`` and ``table_drop`` are table-lifecycle intents and have no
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
    (
        "remove_partitioning",
        "suggest_partition_remove_partitioning",
        "supports_remove_partitioning",
    ),
    ("table_drop", "suggest_partition_table_drop", None),
)

#: operation -> the protocol that declares its suggestion method. A dialect
#: that does not answer the protocol has no method to call; that absence is a
#: structural fact, so it is asked as a type question instead of probing for a
#: name.
OPERATION_PROTOCOLS: Dict[str, type] = {
    "build": PartitionBuildSuggestionSupport,
    "add": PartitionAddSuggestionSupport,
    "split": PartitionSplitSuggestionSupport,
    "merge": PartitionMergeSuggestionSupport,
    "exchange": PartitionExchangeSuggestionSupport,
    "truncate": PartitionTruncateSuggestionSupport,
    "analyze": PartitionAnalyzeSuggestionSupport,
    "check": PartitionCheckSuggestionSupport,
    "optimize": PartitionOptimizeSuggestionSupport,
    "rebuild": PartitionRebuildSuggestionSupport,
    "repair": PartitionRepairSuggestionSupport,
    "coalesce": PartitionCoalesceSuggestionSupport,
    "retention": PartitionRetentionSuggestionSupport,
    "drop": PartitionDropSuggestionSupport,
    "remove_partitioning": PartitionRemovePartitioningSuggestionSupport,
    "table_drop": PartitionTableDropSuggestionSupport,
}

#: operation -> its suggestion method, each read by its declared name.
SUGGESTION_METHODS: Dict[str, Callable[[Any, Any], Any]] = {
    "build": lambda dialect, request: dialect.suggest_partition_build(request),
    "add": lambda dialect, request: dialect.suggest_partition_add(request),
    "split": lambda dialect, request: dialect.suggest_partition_split(request),
    "merge": lambda dialect, request: dialect.suggest_partition_merge(request),
    "exchange": lambda dialect, request: dialect.suggest_partition_exchange(request),
    "truncate": lambda dialect, request: dialect.suggest_partition_truncate(request),
    "analyze": lambda dialect, request: dialect.suggest_partition_analyze(request),
    "check": lambda dialect, request: dialect.suggest_partition_check(request),
    "optimize": lambda dialect, request: dialect.suggest_partition_optimize(request),
    "rebuild": lambda dialect, request: dialect.suggest_partition_rebuild(request),
    "repair": lambda dialect, request: dialect.suggest_partition_repair(request),
    "coalesce": lambda dialect, request: dialect.suggest_partition_coalesce(request),
    "retention": lambda dialect, request: dialect.suggest_partition_retention(request),
    "drop": lambda dialect, request: dialect.suggest_partition_drop(request),
    "remove_partitioning": (
        lambda dialect, request: dialect.suggest_partition_remove_partitioning(request)
    ),
    "table_drop": lambda dialect, request: dialect.suggest_partition_table_drop(request),
}

#: capability probe name -> its declared read.
PROBES: Dict[str, Callable[[Any], bool]] = {
    "supports_add_partition": lambda dialect: dialect.supports_add_partition(),
    "supports_split_partition": lambda dialect: dialect.supports_split_partition(),
    "supports_merge_partition": lambda dialect: dialect.supports_merge_partition(),
    "supports_exchange_partition": lambda dialect: dialect.supports_exchange_partition(),
    "supports_truncate_partition": lambda dialect: dialect.supports_truncate_partition(),
    "supports_analyze_partition": lambda dialect: dialect.supports_analyze_partition(),
    "supports_check_partition": lambda dialect: dialect.supports_check_partition(),
    "supports_optimize_partition": lambda dialect: dialect.supports_optimize_partition(),
    "supports_rebuild_partition": lambda dialect: dialect.supports_rebuild_partition(),
    "supports_repair_partition": lambda dialect: dialect.supports_repair_partition(),
    "supports_coalesce_partition": lambda dialect: dialect.supports_coalesce_partition(),
    "supports_drop_partition": lambda dialect: dialect.supports_drop_partition(),
    "supports_remove_partitioning": lambda dialect: dialect.supports_remove_partitioning(),
}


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


#: Scratch DDL, kept as readable SQL because it is the fixture, not the subject.
SETUP_SQL: Tuple[str, ...] = (
    f"CREATE TABLE {SCRATCH_TABLE} ("
    f" id BIGINT NOT NULL,"
    f" {PARTITION_COLUMN} DATE NOT NULL,"
    f" payload VARCHAR(255),"
    f" KEY idx_created_at ({PARTITION_COLUMN})"
    f") PARTITION BY RANGE COLUMNS ({PARTITION_COLUMN}) ("
    f" PARTITION p2026_01 VALUES LESS THAN ('2026-02-01'),"
    f" PARTITION p2026_02 VALUES LESS THAN ('2026-03-01'))",
    f"CREATE TABLE {STAGING_TABLE} ("
    f" id BIGINT NOT NULL, {PARTITION_COLUMN} DATE NOT NULL, payload VARCHAR(255),"
    f" KEY idx_created_at ({PARTITION_COLUMN}))",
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
        "build": PartitionBuildRequest(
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
        "add": PartitionAddRequest(
            STRATEGY,
            table=table,
            definitions=[_definition(dialect, "p2026_03", next_upper)],
        ),
        "split": PartitionSplitRequest(
            STRATEGY,
            table=table,
            source=second,
            target=[
                _definition(dialect, "p2026_02a", "2026-02-15"),
                _definition(dialect, "p2026_02b", "2026-03-01"),
            ],
        ),
        "merge": PartitionMergeRequest(STRATEGY, table=table, names=(first, second)),
        "exchange": PartitionExchangeRequest(
            STRATEGY,
            table=table,
            names=(first,),
            target=(Table(dialect, STAGING_TABLE),),
        ),
        "truncate": PartitionTruncateRequest(STRATEGY, table=table, names=(last,)),
        "analyze": PartitionAnalyzeRequest(STRATEGY, table=table, names=(first,)),
        "check": PartitionCheckRequest(STRATEGY, table=table, names=(first,)),
        "optimize": PartitionOptimizeRequest(STRATEGY, table=table, names=(first,)),
        "rebuild": PartitionRebuildRequest(STRATEGY, table=table, names=(first,)),
        "repair": PartitionRepairRequest(STRATEGY, table=table, names=(first,)),
        "coalesce": PartitionCoalesceRequest(STRATEGY, table=table, count=1),
        "retention": PartitionRetentionRequest(
            STRATEGY,
            table=table,
            cutoff="2026-02-01",
            definitions=[
                _definition(dialect, "p2026_01", "2026-02-01"),
                _definition(dialect, "p2026_02", "2026-03-01"),
            ],
        ),
        "drop": PartitionDropRequest(STRATEGY, table=table, names=(last,)),
        "remove_partitioning": PartitionRemovePartitioningRequest(STRATEGY, table=table),
        "table_drop": PartitionTableDropRequest(STRATEGY, table=table),
    }
    steps: List[Step] = []
    for operation, method, probe in OPERATIONS:
        steps.append(
            Step(
                operation=operation,
                method=method,
                probe=probe,
                request=requests[operation],
                # ``partition_build`` answers a CREATE TABLE clause, not a standalone
                # statement; EXCHANGE PARTITION waits on a metadata lock when
                # another session holds one, so it is shown rather than applied.
                executable=operation not in ("build", "exchange"),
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
        if not isinstance(dialect, OPERATION_PROTOCOLS[step.operation]):
            summary.unimplemented += 1
            print(f"\n[{step.operation}] {step.method} -> structurally absent")
            continue
        capable = True
        if step.probe is not None:
            capable = PROBES[step.probe](dialect)
            print(f"\n[{step.operation}] probe {step.probe} -> {capable}")
        answer = SUGGESTION_METHODS[step.operation](dialect, step.request)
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


def _words(items: Iterable[Any]) -> str:
    """Format a tuple of closed-vocabulary members as words."""
    return ", ".join(
        str(item.value) if isinstance(item, Enum) else str(item) for item in items
    )


def _print_step(position: int, step: Any) -> None:
    """Print one plan step: its role, the object it addresses and its SQL."""
    target = f" target={step.target}" if step.target else ""
    print(f"    step {position}: {step.role.value}{target}")
    if step.statement is None:
        print("      SQL: <none -- the consumer materialises this role>")
        return
    sql, params = step.statement.to_sql()
    print(f"      SQL: {sql}")
    if params:
        print(f"      params: {tuple(params)}")


def _print_plan(title: str, answer: Any) -> None:
    """Print one table-lifecycle answer: the plan, its promises and warnings."""
    print(f"\n  {title}: {answer.status.value} / {answer.state.value}")
    print(f"    inline={answer.inline} transactional_ddl={answer.transactional_ddl}")
    print(f"    failure policy: {answer.failure_policy.value}")
    if answer.advisories:
        print(f"    advisories: {_words(answer.advisories)}")
        print("      (warnings only -- the chain is still returned and executable)")
    else:
        print("    advisories: <none>")
    if answer.alternatives:
        print(f"    alternatives: {_words(answer.alternatives)}")
    if answer.reason:
        print(f"    reason: {answer.reason}")
    if answer.steps:
        for position, step in enumerate(answer.steps, 1):
            _print_step(position, step)
    else:
        print("    steps: <none -- the answer is the single table statement>")
    generated = answer.generated_key if isinstance(answer, CreateTableSuggestion) else None
    if generated is not None:
        print(
            f"    generated key: mechanism={generated.mechanism.value} "
            f"origin={generated.origin.value} action={generated.action.value}"
        )
        sequence = generated.sequence
        if sequence is not None:
            print(
                f"      sequence plan: create={sequence.create} "
                f"name={sequence.name or '<the caller names it>'} "
                f"owned_by={sequence.owned_by}"
            )
        if generated.alternatives:
            print(f"      alternatives: {_words(generated.alternatives)}")
        if generated.reason:
            print(f"      reason: {generated.reason}")


def _run_table_lifecycle(backend, dialect, apply: bool) -> None:
    """Show the CREATE TABLE / DROP TABLE suggestion pair on the staging table."""
    print("\n[table lifecycle]")
    table = Table(dialect, STAGING_TABLE)
    created = dialect.suggest_create_table(
        CreateTableRequest(
            table=table,
            indexes=(IndexShape(name="ix_stage_created", columns=(PARTITION_COLUMN,)),),
            comments=CommentShape(table=True, table_text="staging table"),
            constraints=(
                ConstraintShape(kind=ConstraintKind.UNIQUE, name="uq_stage_id"),
                ConstraintShape(kind=ConstraintKind.FOREIGN_KEY, name="fk_stage_owner"),
            ),
            partition=PartitionBuildRequest(
                STRATEGY,
                keys=(Column(dialect, PARTITION_COLUMN),),
                definitions=[_definition(dialect, "p2026_01", "2026-02-01")],
                requested=(PartitionProperty.TABLE,),
            ),
            generated_key=GeneratedKeyRequest(
                default_type=IntegerType(dialect),
                preference=GeneratedKeyPreference.SEQUENCE,
                owner=f"{STAGING_TABLE}.id",
            ),
        )
    )
    _print_plan("suggest_create_table", created)
    children = [step for step in created.steps if step.role is TableStepRole.PARTITION_CHILD]
    print(f"    partition child steps: {len(children)} -- MariaDB inlines PARTITION BY")
    print("    foreign keys: last inside the TABLE step -- MariaDB accepts them in CREATE TABLE")

    refused = dialect.suggest_create_table(
        CreateTableRequest(
            table=table,
            generated_key=GeneratedKeyRequest(
                default_type=IntegerType(dialect),
                preference=GeneratedKeyPreference.SERIAL,
                owner=f"{STAGING_TABLE}.id",
            ),
        )
    )
    _print_plan("suggest_create_table (SERIAL key)", refused)

    child_ready = apply and dialect.supports_drop_constraint()
    if child_ready:
        backend.execute(
            f"CREATE TABLE {CHILD_TABLE} (id BIGINT NOT NULL, stage_created DATE, "
            f"CONSTRAINT fk_stage_created FOREIGN KEY (stage_created) "
            f"REFERENCES {STAGING_TABLE} ({PARTITION_COLUMN}))"
        )
    if apply and dialect.supports_create_sequence():
        backend.execute(f"CREATE SEQUENCE IF NOT EXISTS {EXTERNAL_SEQUENCE}")
    dropped = dialect.suggest_drop_table(
        DropTableRequest(
            table=table,
            inbound_foreign_keys=(f"{CHILD_TABLE}.fk_stage_created",),
            owned_sequences=(OWNED_SEQUENCE,),
            external_sequences=(EXTERNAL_SEQUENCE,),
        )
    )
    _print_plan("suggest_drop_table", dropped)
    print("    sequence dispositions:")
    for name, disposition in dropped.sequence_dispositions:
        print(f"      {name}: {disposition.value}")
    print("      (MariaDB owns no sequence through the table: a kept one needs its own drop)")
    if apply and dropped.state is SuggestionValueState.VALUED:
        for statement in dropped.statements:
            backend.execute(*statement.to_sql())
        print(f"    applied: {len(dropped.statements)} statement(s) executed")
    if child_ready:
        backend.execute(f"DROP TABLE IF EXISTS {CHILD_TABLE}")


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
        print(
            "set MARIADB_HOST / MARIADB_PORT / MARIADB_DATABASE / MARIADB_USER / MARIADB_PASSWORD",
            file=sys.stderr,
        )
        return 2

    backend.introspect_and_adapt()
    dialect = backend.dialect
    schema = config.database or ""
    print(f"connected: {config.host}:{config.port} database={schema}")
    print(f"dialect: {dialect.name} version={dialect.version}")
    print(f"mode: {'apply' if args.apply else 'dry run'}")
    print(f"table partitioning: {dialect.supports_table_partitioning()}")

    try:
        if args.apply:
            for statement in SETUP_SQL:
                backend.execute(statement)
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
                *DropTableStatement(dialect, Table(dialect, SCRATCH_TABLE), if_exists=True).to_sql()
            )
            backend.execute(
                *DropTableStatement(dialect, Table(dialect, STAGING_TABLE), if_exists=True).to_sql()
            )
            backend.execute(
                *DropTableStatement(dialect, Table(dialect, CHILD_TABLE), if_exists=True).to_sql()
            )
            if dialect.supports_drop_sequence():
                backend.execute(f"DROP SEQUENCE IF EXISTS {EXTERNAL_SEQUENCE}")
        backend.disconnect()

    print("\nsummary")
    print(f"  valued={summary.valued} refused={summary.refused} absent={summary.absent}")
    print(
        f"  executed={summary.executed} skipped={summary.skipped} unimplemented={summary.unimplemented}"
    )
    for failure in summary.failures:
        print(f"  failure: {failure}")
    return 1 if summary.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
