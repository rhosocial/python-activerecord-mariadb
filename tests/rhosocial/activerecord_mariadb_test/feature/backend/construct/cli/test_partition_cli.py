# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/cli/test_partition_cli.py
"""Offline CLI contracts for MariaDB's partition maintenance commands.

The shared runner in ``rhosocial.activerecord.backend.cli.partition`` owns the
vocabulary, request construction, rendering and exit codes; this backend's
adapter supplies the dialect, the table resolver and MariaDB's expression
classes. These tests drive the runner through the adapter with a fake backend,
so no server is needed.

Only the operations MariaDB actually advertises are exercised: the twenty whose
suggestion protocol the dialect implements. The six protocol-less operations
are asserted to be reported ``absent`` by ``partition status`` and are
otherwise out of scope.
"""

import argparse
import io
import json
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Optional

import pytest
from rhosocial.activerecord.backend.cli import partition as partition_cli
from rhosocial.activerecord.backend.suggestion import PartitionOperation
from rhosocial.activerecord.backend.suggestion import protocols as suggestion_protocols

from rhosocial.activerecord.backend.impl.mariadb.cli import partition as mod
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

EXIT_ACTION = partition_cli.EXIT_ACTION
EXIT_REFUSED = partition_cli.EXIT_REFUSED
EXIT_NO_ACTION = partition_cli.EXIT_NO_ACTION
EXIT_USAGE = partition_cli.EXIT_USAGE
EXIT_EXECUTION = partition_cli.EXIT_EXECUTION

#: ``handle`` maps a ValueError (a refused name or option) to exit 2.
EXIT_ARGUMENT_ERROR = 2
#: ``handle`` maps a connection or query failure to exit 1.
EXIT_BACKEND_ERROR = 1


# ---------------------------------------------------------------------------
# A fake, offline backend: dialect, introspector and an execute log
# ---------------------------------------------------------------------------


def _bound(name, upper=None, row_count=None, size_bytes=None):
    return SimpleNamespace(
        name=name,
        lower=None,
        upper=upper,
        values=(),
        row_count=row_count,
        size_bytes=size_bytes,
    )


def _state(*bounds, scheme="RANGE", keys=("id",)):
    return SimpleNamespace(
        scheme=SimpleNamespace(value=scheme),
        key_columns=tuple(keys),
        bounds=tuple(bounds),
    )


class _Introspector:
    """Replays queued partition states and records how it was asked."""

    def __init__(self, *states):
        self.states = list(states)
        self.calls = []

    def clear_cache(self):
        self.calls.append("clear")

    def get_partition_state(self, table, schema=None, include_stats=False):
        self.calls.append((table, schema, include_stats))
        if len(self.states) > 1:
            return self.states.pop(0)
        return self.states[0] if self.states else None


class _Backend:
    """A connected-backend stand-in with the lifecycle the CLI expects."""

    def __init__(self, *states, dialect=None):
        self.dialect = dialect or MariaDBDialect(version=(11, 4, 0))
        self.introspector = _Introspector(*states)
        self.executed = []
        self.execution_error = None
        self.disconnected = False

    def introspect_and_adapt(self):
        pass

    def execute(self, sql, params=None, *, options=None):
        if self.execution_error is not None:
            raise self.execution_error
        self.executed.append((sql, params))

    def disconnect(self):
        self.disconnected = True


@pytest.fixture
def parser():
    root = argparse.ArgumentParser(prog="mariadb")
    subparsers = root.add_subparsers(dest="command", required=True)
    mod.create_parser(subparsers)
    return root


def _invoke(parser, argv, backend, monkeypatch, capfd):
    """Parse *argv*, run the MariaDB adapter, and return (code, out, err)."""
    args = parser.parse_args(argv)
    monkeypatch.setattr(mod._ADAPTER, "open_backend", lambda parsed: backend)
    with pytest.raises(SystemExit) as excinfo:
        mod.handle(args)
    captured = capfd.readouterr()
    return excinfo.value.code, captured.out, captured.err


# ---------------------------------------------------------------------------
# The plan matrix: one structured case per advertised operation
# ---------------------------------------------------------------------------

_ADVERTISED = frozenset(
    {
        PartitionOperation.BUILD,
        PartitionOperation.ADD,
        PartitionOperation.DROP,
        PartitionOperation.TRUNCATE,
        PartitionOperation.DETACH,
        PartitionOperation.ATTACH,
        PartitionOperation.EXCHANGE,
        PartitionOperation.SPLIT,
        PartitionOperation.COALESCE,
        PartitionOperation.REMOVE_PARTITIONING,
        PartitionOperation.MOVE,
        PartitionOperation.ANALYZE,
        PartitionOperation.CHECK,
        PartitionOperation.OPTIMIZE,
        PartitionOperation.REBUILD,
        PartitionOperation.REPAIR,
        PartitionOperation.RETENTION,
        PartitionOperation.TABLE_DROP,
        PartitionOperation.SUB_SPLIT,
        PartitionOperation.SUB_MERGE,
    }
)


@dataclass(frozen=True)
class _PlanCase:
    id: str
    operation: PartitionOperation
    argv: tuple
    code: int
    status: str
    state: str
    sql: tuple = ()
    alternatives: tuple = ()
    direct: Optional[bool] = None


_PLAN_CASES = (
    _PlanCase(
        "build-valued",
        PartitionOperation.BUILD,
        (
            "--op",
            "build",
            "--strategy",
            "RANGE",
            "--key",
            "id",
            "--definition",
            "p0=100",
            "--definition",
            "p1=MAXVALUE",
        ),
        EXIT_ACTION,
        "satisfied",
        "valued",
        (
            "PARTITION BY RANGE (`id`) "
            "(PARTITION `p0` VALUES LESS THAN (100), PARTITION `p1` VALUES LESS THAN (MAXVALUE))",
        ),
    ),
    _PlanCase(
        "add-valued",
        PartitionOperation.ADD,
        ("--op", "add", "--strategy", "RANGE", "--definition", "p2=300"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` ADD PARTITION (PARTITION `p2` VALUES LESS THAN (300))",),
        direct=True,
    ),
    _PlanCase(
        "drop-valued",
        PartitionOperation.DROP,
        ("--op", "drop", "--strategy", "RANGE", "--name", "p0"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` DROP PARTITION `p0`",),
        direct=True,
    ),
    _PlanCase(
        "drop-absent-without-names",
        PartitionOperation.DROP,
        ("--op", "drop", "--strategy", "RANGE"),
        EXIT_NO_ACTION,
        "satisfied",
        "absent",
        direct=True,
    ),
    _PlanCase(
        "drop-refused-for-hash",
        PartitionOperation.DROP,
        ("--op", "drop", "--strategy", "HASH", "--name", "p0"),
        EXIT_REFUSED,
        "refused",
        "absent",
        alternatives=("build",),
        direct=True,
    ),
    _PlanCase(
        "truncate-valued",
        PartitionOperation.TRUNCATE,
        ("--op", "truncate", "--strategy", "RANGE", "--name", "p0"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` TRUNCATE PARTITION `p0`",),
        direct=True,
    ),
    _PlanCase(
        "detach-refused",
        PartitionOperation.DETACH,
        ("--op", "detach", "--strategy", "RANGE", "--name", "p0", "--target-table", "plain"),
        EXIT_REFUSED,
        "refused",
        "absent",
        alternatives=("exchange",),
        direct=False,
    ),
    _PlanCase(
        "attach-refused",
        PartitionOperation.ATTACH,
        ("--op", "attach", "--strategy", "RANGE", "--name", "p0", "--target-table", "plain"),
        EXIT_REFUSED,
        "refused",
        "absent",
        alternatives=("exchange",),
        direct=False,
    ),
    _PlanCase(
        "exchange-valued",
        PartitionOperation.EXCHANGE,
        ("--op", "exchange", "--strategy", "RANGE", "--name", "p0", "--target-table", "plain"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` EXCHANGE PARTITION `p0` WITH TABLE `plain`",),
        direct=True,
    ),
    _PlanCase(
        "split-valued-through-reorganize",
        PartitionOperation.SPLIT,
        (
            "--op",
            "split",
            "--strategy",
            "RANGE",
            "--source",
            "p0",
            "--target",
            "p0a=100",
            "--target",
            "p0b=MAXVALUE",
        ),
        EXIT_ACTION,
        "satisfied",
        "valued",
        (
            "ALTER TABLE `orders` REORGANIZE PARTITION `p0` INTO "
            "(PARTITION `p0a` VALUES LESS THAN (100), PARTITION `p0b` VALUES LESS THAN (MAXVALUE))",
        ),
        direct=False,
    ),
    _PlanCase(
        "coalesce-valued",
        PartitionOperation.COALESCE,
        ("--op", "coalesce", "--strategy", "HASH", "--count", "2"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` COALESCE PARTITION 2",),
        direct=True,
    ),
    _PlanCase(
        "coalesce-refused-for-range",
        PartitionOperation.COALESCE,
        ("--op", "coalesce", "--strategy", "RANGE", "--count", "2"),
        EXIT_REFUSED,
        "refused",
        "absent",
        alternatives=("remove_partitioning",),
        direct=True,
    ),
    _PlanCase(
        "remove-partitioning-valued",
        PartitionOperation.REMOVE_PARTITIONING,
        ("--op", "remove_partitioning", "--strategy", "RANGE"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` REMOVE PARTITIONING",),
        direct=True,
    ),
    _PlanCase(
        "move-refused",
        PartitionOperation.MOVE,
        ("--op", "move", "--strategy", "RANGE", "--name", "p0", "--destination", "fast"),
        EXIT_REFUSED,
        "refused",
        "absent",
        alternatives=("rebuild",),
        direct=False,
    ),
    _PlanCase(
        "analyze-valued",
        PartitionOperation.ANALYZE,
        ("--op", "analyze", "--strategy", "RANGE", "--name", "p0"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` ANALYZE PARTITION `p0`",),
        direct=True,
    ),
    _PlanCase(
        "analyze-absent-without-names",
        PartitionOperation.ANALYZE,
        ("--op", "analyze", "--strategy", "RANGE"),
        EXIT_NO_ACTION,
        "satisfied",
        "absent",
        direct=True,
    ),
    _PlanCase(
        "check-valued",
        PartitionOperation.CHECK,
        ("--op", "check", "--strategy", "RANGE", "--name", "p0"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` CHECK PARTITION `p0`",),
        direct=True,
    ),
    _PlanCase(
        "optimize-valued",
        PartitionOperation.OPTIMIZE,
        ("--op", "optimize", "--strategy", "RANGE", "--name", "p0"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` OPTIMIZE PARTITION `p0`",),
        direct=True,
    ),
    _PlanCase(
        "rebuild-valued",
        PartitionOperation.REBUILD,
        ("--op", "rebuild", "--strategy", "RANGE", "--name", "p0"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` REBUILD PARTITION `p0`",),
        direct=True,
    ),
    _PlanCase(
        "repair-valued",
        PartitionOperation.REPAIR,
        ("--op", "repair", "--strategy", "RANGE", "--name", "p0"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` REPAIR PARTITION `p0`",),
        direct=True,
    ),
    _PlanCase(
        "retention-valued",
        PartitionOperation.RETENTION,
        (
            "--op",
            "retention",
            "--strategy",
            "RANGE",
            "--cutoff",
            "2025-01-01",
            "--definition",
            "p0=2024-01-01",
            "--definition",
            "p1=2024-06-01",
        ),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("ALTER TABLE `orders` DROP PARTITION `p0`", "ALTER TABLE `orders` DROP PARTITION `p1`"),
    ),
    _PlanCase(
        "retention-absent-before-cutoff",
        PartitionOperation.RETENTION,
        (
            "--op",
            "retention",
            "--strategy",
            "RANGE",
            "--cutoff",
            "2020-01-01",
            "--definition",
            "p0=2024-01-01",
        ),
        EXIT_NO_ACTION,
        "satisfied",
        "absent",
    ),
    _PlanCase(
        "retention-refused-for-hash",
        PartitionOperation.RETENTION,
        (
            "--op",
            "retention",
            "--strategy",
            "HASH",
            "--cutoff",
            "2025-01-01",
            "--definition",
            "p0=2024-01-01",
        ),
        EXIT_REFUSED,
        "refused",
        "absent",
        alternatives=("retention",),
    ),
    _PlanCase(
        "table-drop-valued",
        PartitionOperation.TABLE_DROP,
        ("--op", "table_drop"),
        EXIT_ACTION,
        "satisfied",
        "valued",
        ("DROP TABLE `orders`",),
    ),
    _PlanCase(
        "sub-split-valued",
        PartitionOperation.SUB_SPLIT,
        (
            "--op",
            "sub_split",
            "--strategy",
            "RANGE",
            "--source",
            "p0",
            "--target",
            "p0a=100",
            "--target",
            "p0b=MAXVALUE",
        ),
        EXIT_ACTION,
        "satisfied",
        "valued",
        (
            "ALTER TABLE `orders` REORGANIZE PARTITION `p0` INTO "
            "(PARTITION `p0a` VALUES LESS THAN (100), PARTITION `p0b` VALUES LESS THAN (MAXVALUE))",
        ),
        direct=False,
    ),
    _PlanCase(
        "sub-merge-valued",
        PartitionOperation.SUB_MERGE,
        (
            "--op",
            "sub_merge",
            "--strategy",
            "RANGE",
            "--name",
            "p0",
            "--name",
            "p1",
            "--target",
            "p0=MAXVALUE",
        ),
        EXIT_ACTION,
        "satisfied",
        "valued",
        (
            "ALTER TABLE `orders` REORGANIZE PARTITION `p0`, `p1` INTO "
            "(PARTITION `p0` VALUES LESS THAN (MAXVALUE))",
        ),
        direct=False,
    ),
)


def _protocol(operation):
    suffix = "".join(part.capitalize() for part in operation.value.split("_"))
    return getattr(suggestion_protocols, f"Partition{suffix}SuggestionSupport")


def test_the_matrix_covers_every_advertised_operation():
    """The twenty protocol-bearing operations, no more and no fewer."""
    dialect = MariaDBDialect(version=(11, 4, 0))
    implemented = {op for op in PartitionOperation if isinstance(dialect, _protocol(op))}
    assert implemented == _ADVERTISED
    assert {case.operation for case in _PLAN_CASES} == _ADVERTISED


@pytest.mark.parametrize("case", _PLAN_CASES, ids=lambda case: case.id)
def test_plan_reports_the_structured_answer(parser, monkeypatch, capfd, case):
    backend = _Backend()

    code, out, err = _invoke(
        parser,
        ["partition", "plan", "--table", "orders", "-o", "json", *case.argv],
        backend,
        monkeypatch,
        capfd,
    )

    assert err == ""
    assert code == case.code
    payload = json.loads(out)
    assert payload["operation"] == case.operation.value
    assert payload["table"] == "orders"
    assert payload["implemented"] is True
    assert payload["status"] == case.status
    assert payload["state"] == case.state
    if case.direct is None:
        assert payload["direct_support"] is None
    else:
        assert payload["direct_support"] is case.direct
    assert [item["sql"].strip() for item in payload["sql"]] == list(case.sql)
    assert all(item["params"] == [] for item in payload["sql"])
    assert payload["alternatives"] == list(case.alternatives)
    # Planning never executes DDL, and the backend is always disconnected.
    assert backend.executed == []
    assert backend.disconnected is True


def test_a_valued_chain_without_direct_support_is_marked_equivalent(parser, monkeypatch, capfd):
    """SPLIT is valued through REORGANIZE while its own probe answers False."""
    code, out, _ = _invoke(
        parser,
        [
            "partition",
            "plan",
            "--table",
            "orders",
            "-o",
            "json",
            "--op",
            "split",
            "--strategy",
            "RANGE",
            "--source",
            "p0",
            "--target",
            "p0a=100",
            "--target",
            "p0b=MAXVALUE",
        ],
        _Backend(),
        monkeypatch,
        capfd,
    )
    payload = json.loads(out)
    assert code == EXIT_ACTION
    assert payload["direct_support"] is False
    assert payload["equivalent_support"] is True


def test_a_directly_supported_operation_is_not_marked_equivalent(parser, monkeypatch, capfd):
    code, out, _ = _invoke(
        parser,
        [
            "partition",
            "plan",
            "--table",
            "orders",
            "-o",
            "json",
            "--op",
            "drop",
            "--strategy",
            "RANGE",
            "--name",
            "p0",
        ],
        _Backend(),
        monkeypatch,
        capfd,
    )
    payload = json.loads(out)
    assert code == EXIT_ACTION
    assert payload["direct_support"] is True
    assert payload["equivalent_support"] is False


def test_a_missing_strategy_is_a_usage_error(parser, monkeypatch, capfd):
    code, out, _ = _invoke(
        parser,
        ["partition", "plan", "--table", "orders", "--op", "drop", "--name", "p0"],
        _Backend(),
        monkeypatch,
        capfd,
    )
    assert code == EXIT_USAGE
    assert "no partition strategy" in out


# ---------------------------------------------------------------------------
# Parser surface
# ---------------------------------------------------------------------------


class TestParserSurface:
    def test_registers_every_verb(self, parser):
        cases = {
            "status": ["partition", "status"],
            "list": ["partition", "list", "--table", "orders"],
            "plan": [
                "partition",
                "plan",
                "--table",
                "orders",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
            ],
            "apply": [
                "partition",
                "apply",
                "--table",
                "orders",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
            ],
            "reorganize": [
                "partition",
                "reorganize",
                "--table",
                "orders",
                "--name",
                "p0",
                "--definition",
                "p0=100",
            ],
        }
        for verb, argv in cases.items():
            assert parser.parse_args(argv).partition_command == verb

    def test_op_choices_are_the_whole_operation_vocabulary(self, parser):
        for operation in PartitionOperation:
            args = parser.parse_args(
                [
                    "partition",
                    "plan",
                    "--table",
                    "orders",
                    "--op",
                    operation.value,
                    "--strategy",
                    "RANGE",
                ]
            )
            assert args.op == operation.value
        with pytest.raises(SystemExit):
            parser.parse_args(
                ["partition", "plan", "--table", "orders", "--op", "nope", "--strategy", "RANGE"]
            )

    def test_output_defaults_to_table_and_accepts_json(self, parser):
        base = ["partition", "plan", "--table", "orders", "--op", "drop", "--strategy", "RANGE"]
        assert parser.parse_args(base).format == "table"
        for flag in ("-o", "--output", "--format"):
            assert parser.parse_args(base + [flag, "json"]).format == "json"
        with pytest.raises(SystemExit):
            parser.parse_args(base + ["-o", "csv"])

    def test_only_apply_takes_yes(self, parser):
        plan = parser.parse_args(
            ["partition", "plan", "--table", "orders", "--op", "drop", "--strategy", "RANGE"]
        )
        assert not hasattr(plan, "yes")
        apply_args = parser.parse_args(
            [
                "partition",
                "apply",
                "--table",
                "orders",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--yes",
            ]
        )
        assert apply_args.yes is True

    def test_connection_flags_are_shared(self, parser):
        args = parser.parse_args(
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--host",
                "db",
                "--port",
                "3307",
                "--database",
                "shop",
                "--user",
                "u",
                "--password",
                "p",
                "--charset",
                "utf8mb3",
                "--ssl",
                "disabled",
                "--async",
                "--named-connection",
                "app.connections.prod",
                "--conn-param",
                "k=v",
            ]
        )
        assert args.host == "db"
        assert args.port == 3307
        assert args.database == "shop"
        assert args.user == "u"
        assert args.password == "p"
        assert args.charset == "utf8mb3"
        assert args.ssl == "disabled"
        assert args.is_async is True
        assert args.named_connection == "app.connections.prod"
        assert args.connection_params == ["k=v"]

    def test_main_parser_accepts_partition(self):
        from rhosocial.activerecord.backend.impl.mariadb.__main__ import parse_args

        args = parse_args(["partition", "status"])
        assert args.command == "partition"
        assert args.partition_command == "status"

    def test_command_table_lists_partition(self):
        from rhosocial.activerecord.backend.impl.mariadb.cli import COMMAND_NAMES, get_handler

        assert "partition" in COMMAND_NAMES
        assert get_handler("partition") is mod.handle

    def test_reorganize_uses_format_not_output(self, parser):
        args = parser.parse_args(
            [
                "partition",
                "reorganize",
                "--table",
                "orders",
                "--name",
                "p0",
                "--definition",
                "p0=100",
                "--format",
                "json",
            ]
        )
        assert args.format == "json"
        with pytest.raises(SystemExit):
            parser.parse_args(
                [
                    "partition",
                    "reorganize",
                    "--table",
                    "orders",
                    "--name",
                    "p0",
                    "--definition",
                    "p0=100",
                    "-o",
                    "json",
                ]
            )


# ---------------------------------------------------------------------------
# Adapter: table resolution, definition grammar and subpartition grammar
# ---------------------------------------------------------------------------


class TestTableResolution:
    def test_qualified_table_reaches_the_catalog_for_plan(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "shop.orders",
                "-o",
                "json",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["table"] == "shop.orders"
        assert payload["sql"][0]["sql"] == "ALTER TABLE `shop`.`orders` DROP PARTITION `p0`"

    def test_catalog_override_qualifies_the_table(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--catalog",
                "shop",
                "-o",
                "json",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["table"] == "shop.orders"
        assert payload["sql"][0]["sql"] == "ALTER TABLE `shop`.`orders` DROP PARTITION `p0`"

    def test_catalog_conflicting_with_the_name_is_refused(self, parser, monkeypatch, capfd):
        code, _, err = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "shop.orders",
                "--catalog",
                "other",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ARGUMENT_ERROR
        assert "names database 'shop'" in err
        assert "--catalog names 'other'" in err

    def test_schema_is_refused_because_mariadb_has_one_namespace_level(
        self, parser, monkeypatch, capfd
    ):
        code, _, err = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--schema",
                "s",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ARGUMENT_ERROR
        assert "no inner schema" in err

    def test_three_part_name_is_refused(self, parser, monkeypatch, capfd):
        code, _, err = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "a.b.c",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ARGUMENT_ERROR
        assert "at most one qualifier" in err

    def test_qualified_table_reaches_the_schema_for_list(self, parser, monkeypatch, capfd):
        backend = _Backend(_state(_bound("p0", "100")))
        code, out, _ = _invoke(
            parser,
            ["partition", "list", "--table", "shop.orders", "-o", "json"],
            backend,
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ACTION
        assert json.loads(out)["table"] == "shop.orders"
        assert backend.introspector.calls[-1] == ("orders", "shop", False)


class TestDefinitionGrammar:
    def test_in_list_renders_values_in(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "-o",
                "json",
                "--op",
                "build",
                "--strategy",
                "LIST",
                "--key",
                "id",
                "--definition",
                "p0=IN:1,2,3",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["sql"][0]["sql"].strip() == (
            "PARTITION BY LIST (`id`) (PARTITION `p0` VALUES IN (1, 2, 3))"
        )

    def test_lt_list_renders_a_multi_column_bound(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "-o",
                "json",
                "--op",
                "build",
                "--strategy",
                "RANGE COLUMNS",
                "--key",
                "created_at",
                "--definition",
                "p0=LT:2024-01-01,2024-02-01",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["sql"][0]["sql"].strip() == (
            "PARTITION BY RANGE COLUMNS (`created_at`) "
            "(PARTITION `p0` VALUES LESS THAN ('2024-01-01', '2024-02-01'))"
        )

    def test_quoted_numeric_text_stays_a_string(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "-o",
                "json",
                "--op",
                "add",
                "--strategy",
                "LIST",
                "--definition",
                "p0=IN:'007','008'",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["sql"][0]["sql"] == (
            "ALTER TABLE `orders` ADD PARTITION (PARTITION `p0` VALUES IN ('007', '008'))"
        )

    @pytest.mark.parametrize(
        "definition, message",
        [
            ("p0", "must be NAME=VALUE"),
            ("p0=", "empty partition value"),
            ("=100", "must be NAME=VALUE"),
        ],
    )
    def test_malformed_definition_is_refused(self, parser, monkeypatch, capfd, definition, message):
        code, _, err = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--op",
                "add",
                "--strategy",
                "RANGE",
                "--definition",
                definition,
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ARGUMENT_ERROR
        assert message in err


class TestSubpartitionGrammar:
    def test_hash_subpartition_is_rendered(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "-o",
                "json",
                "--op",
                "build",
                "--strategy",
                "RANGE",
                "--key",
                "id",
                "--definition",
                "p0=100",
                "--subpartition",
                "HASH:tenant_id:2",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert "SUBPARTITION BY HASH (`tenant_id`) SUBPARTITIONS 2" in payload["sql"][0]["sql"]

    @pytest.mark.parametrize(
        "spec, message",
        [
            ("BTREE:id:2", "unknown subpartition strategy"),
            ("HASH:id", "must be STRATEGY:KEYS:COUNT"),
            ("HASH:id:x", "subpartition count must be an integer"),
            ("HASH:id:0", "subpartition count must be positive"),
        ],
    )
    def test_malformed_subpartition_is_refused(self, parser, monkeypatch, capfd, spec, message):
        code, _, err = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--op",
                "build",
                "--strategy",
                "RANGE",
                "--key",
                "id",
                "--definition",
                "p0=100",
                "--subpartition",
                spec,
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ARGUMENT_ERROR
        assert message in err


def test_async_is_refused_by_the_synchronous_command(parser, monkeypatch, capfd):
    code, _, err = _invoke(
        parser,
        [
            "partition",
            "plan",
            "--table",
            "orders",
            "--op",
            "drop",
            "--strategy",
            "RANGE",
            "--name",
            "p0",
            "--async",
        ],
        _Backend(),
        monkeypatch,
        capfd,
    )
    assert code == EXIT_ARGUMENT_ERROR
    assert "synchronous command" in err


def test_a_connection_failure_is_reported(parser, monkeypatch, capfd):
    from rhosocial.activerecord.backend.errors import ConnectionError

    def fail(parsed):
        raise ConnectionError("cannot reach server")

    args = parser.parse_args(["partition", "status"])
    monkeypatch.setattr(mod._ADAPTER, "open_backend", fail)
    with pytest.raises(SystemExit) as excinfo:
        mod.handle(args)
    assert excinfo.value.code == EXIT_BACKEND_ERROR
    assert "cannot reach server" in capfd.readouterr().err


# ---------------------------------------------------------------------------
# Human-readable output
# ---------------------------------------------------------------------------


class TestHumanOutput:
    def test_valued_prints_the_sql(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--op",
                "drop",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ACTION
        assert "drop: satisfied / valued" in out
        assert "  SQL: ALTER TABLE `orders` DROP PARTITION `p0`" in out

    def test_refused_prints_alternatives_and_property_reasons(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--op",
                "attach",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
                "--target-table",
                "plain",
                "--requested",
                "target",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_REFUSED
        assert "attach: refused / absent" in out
        assert "  alternatives: exchange" in out
        assert "  property target: refused -- MariaDB has no ATTACH PARTITION statement" in out

    def test_absent_prints_no_sql(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            ["partition", "plan", "--table", "orders", "--op", "analyze", "--strategy", "RANGE"],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_NO_ACTION
        assert "analyze: satisfied / absent" in out
        assert "SQL:" not in out

    def test_equivalent_support_prints_the_note(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "plan",
                "--table",
                "orders",
                "--op",
                "split",
                "--strategy",
                "RANGE",
                "--source",
                "p0",
                "--target",
                "p0a=100",
                "--target",
                "p0b=MAXVALUE",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ACTION
        assert "no direct statement for the operation" in out
        assert "the chain uses an equivalent mechanism" in out


# ---------------------------------------------------------------------------
# Apply: the chain runs only for a valued answer and only with --yes
# ---------------------------------------------------------------------------


class TestApply:
    def test_valued_chain_runs_on_the_backend(self, parser, monkeypatch, capfd):
        before = _state(_bound("p0", "2024-01-01"), _bound("p1", "2024-06-01"))
        after = _state(_bound("p1", "2024-06-01"))
        backend = _Backend(before, after)

        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "apply",
                "--table",
                "orders",
                "-o",
                "json",
                "--op",
                "retention",
                "--strategy",
                "RANGE",
                "--cutoff",
                "2025-01-01",
                "--definition",
                "p0=2024-01-01",
                "--definition",
                "p1=2024-06-01",
                "--yes",
            ],
            backend,
            monkeypatch,
            capfd,
        )

        assert code == EXIT_ACTION
        assert [sql for sql, _ in backend.executed] == [
            "ALTER TABLE `orders` DROP PARTITION `p0`",
            "ALTER TABLE `orders` DROP PARTITION `p1`",
        ]
        payload = json.loads(out)
        assert payload["applied"] is True
        assert payload["partitions_before"] == ["p0", "p1"]
        assert payload["partitions_after"] == ["p1"]

    @pytest.mark.parametrize(
        "argv, expected",
        [
            (
                [
                    "--op",
                    "attach",
                    "--strategy",
                    "RANGE",
                    "--name",
                    "p0",
                    "--target-table",
                    "plain",
                ],
                EXIT_REFUSED,
            ),
            (["--op", "analyze", "--strategy", "RANGE"], EXIT_NO_ACTION),
        ],
        ids=["refused", "absent"],
    )
    def test_non_valued_operation_is_not_executed(self, parser, monkeypatch, capfd, argv, expected):
        backend = _Backend()
        code, out, _ = _invoke(
            parser,
            ["partition", "apply", "--table", "orders", "-o", "json", *argv, "--yes"],
            backend,
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == expected
        assert payload["state"] == "absent"
        assert "applied" not in payload
        assert backend.executed == []

    def test_valued_without_yes_does_not_execute(self, parser, monkeypatch, capfd):
        backend = _Backend()
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "apply",
                "--table",
                "orders",
                "-o",
                "json",
                "--op",
                "analyze",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            backend,
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_USAGE
        assert payload["applied"] is False
        assert payload["note"] == "pass --yes to execute the chain"
        assert backend.executed == []

    def test_execution_failure_is_reported(self, parser, monkeypatch, capfd):
        backend = _Backend()
        backend.execution_error = RuntimeError("boom")
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "apply",
                "--table",
                "orders",
                "-o",
                "json",
                "--op",
                "analyze",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
                "--yes",
            ],
            backend,
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_EXECUTION
        assert payload["applied"] is False
        assert payload["error"] == "boom"

    def test_apply_without_yes_prints_the_hint(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "apply",
                "--table",
                "orders",
                "--op",
                "analyze",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
            ],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_USAGE
        assert "not applied: pass --yes to execute the chain" in out

    def test_apply_with_yes_prints_the_partition_delta(self, parser, monkeypatch, capfd):
        backend = _Backend(_state(_bound("p0")), _state())
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "apply",
                "--table",
                "orders",
                "--op",
                "analyze",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
                "--yes",
            ],
            backend,
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ACTION
        assert "applied: partitions before=['p0'] after=[]" in out

    def test_execution_failure_is_printed_in_the_table_output(self, parser, monkeypatch, capfd):
        backend = _Backend()
        backend.execution_error = RuntimeError("boom")
        code, out, _ = _invoke(
            parser,
            [
                "partition",
                "apply",
                "--table",
                "orders",
                "--op",
                "analyze",
                "--strategy",
                "RANGE",
                "--name",
                "p0",
                "--yes",
            ],
            backend,
            monkeypatch,
            capfd,
        )
        assert code == EXIT_EXECUTION
        assert "execution failed: boom" in out


# ---------------------------------------------------------------------------
# Status and list: the capability matrix and the live partition state
# ---------------------------------------------------------------------------


class TestStatusAndList:
    def test_status_json_reports_every_operation(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser, ["partition", "status", "-o", "json"], _Backend(), monkeypatch, capfd
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["dialect"] == "MariaDB"
        rows = {row["operation"]: row for row in payload["operations"]}
        assert set(rows) == {operation.value for operation in PartitionOperation}
        assert {name for name, row in rows.items() if row["implemented"]} == {
            operation.value for operation in _ADVERTISED
        }
        assert rows["add"]["probe"] == "supports_add_partition"
        assert rows["add"]["probe_value"] is True
        assert rows["merge"]["implemented"] is False

    def test_status_table_marks_protocols(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(parser, ["partition", "status"], _Backend(), monkeypatch, capfd)
        assert code == EXIT_ACTION
        assert "dialect: MariaDB" in out
        rows = {
            line.split()[0]: line
            for line in out.splitlines()
            if line.strip() and not line.startswith(("dialect:", "operation"))
        }
        assert rows["add"].endswith("implemented")
        assert rows["detach"].endswith("implemented")
        assert rows["merge"].endswith("absent")
        assert rows["sub_add"].endswith("absent")

    def test_status_with_table_reads_the_listing(self, parser, monkeypatch, capfd):
        backend = _Backend(_state(_bound("p0", "100")))
        code, out, _ = _invoke(
            parser,
            ["partition", "status", "--table", "shop.orders", "-o", "json"],
            backend,
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["table"]["table"] == "shop.orders"
        assert payload["table"]["partitions"][0]["name"] == "p0"
        assert backend.introspector.calls[-1] == ("orders", "shop", False)

    def test_list_json_reports_the_live_partitions(self, parser, monkeypatch, capfd):
        backend = _Backend(
            _state(_bound("p0", "100", row_count=10, size_bytes=1024), _bound("p1", "MAXVALUE"))
        )
        code, out, _ = _invoke(
            parser,
            ["partition", "list", "--table", "orders", "-o", "json"],
            backend,
            monkeypatch,
            capfd,
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["scheme"] == "RANGE"
        assert payload["key_columns"] == ["id"]
        assert payload["partitions"][0] == {
            "name": "p0",
            "lower": None,
            "upper": "100",
            "values": [],
            "row_count": 10,
            "size_bytes": 1024,
        }
        assert backend.introspector.calls[-1] == ("orders", None, False)

    def test_list_stats_are_requested_from_the_introspector(self, parser, monkeypatch, capfd):
        backend = _Backend(_state(_bound("p0", "100")))
        code, _, _ = _invoke(
            parser,
            ["partition", "list", "--table", "orders", "--stats", "-o", "json"],
            backend,
            monkeypatch,
            capfd,
        )
        assert code == EXIT_ACTION
        assert backend.introspector.calls[-1] == ("orders", None, True)

    def test_list_text_falls_back_when_rich_is_unavailable(self, parser, monkeypatch, capfd):
        monkeypatch.setattr(partition_cli, "_rich_console", lambda out: None)
        backend = _Backend(
            _state(_bound("p0", "100", row_count=10, size_bytes=1024), _bound("p1", "MAXVALUE"))
        )
        code, out, _ = _invoke(
            parser, ["partition", "list", "--table", "orders"], backend, monkeypatch, capfd
        )
        assert code == EXIT_ACTION
        assert "table: orders" in out
        assert "scheme: RANGE  keys: id" in out
        assert "  p0                       < 100  rows=10 size=1024" in out
        assert "  p1                       < MAXVALUE" in out

    def test_list_without_metadata_is_no_action(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser, ["partition", "list", "--table", "orders"], _Backend(), monkeypatch, capfd
        )
        assert code == EXIT_NO_ACTION
        assert "cannot read partition metadata for this table" in out

    def test_list_json_without_metadata_prints_null(self, parser, monkeypatch, capfd):
        code, out, _ = _invoke(
            parser,
            ["partition", "list", "--table", "orders", "-o", "json"],
            _Backend(),
            monkeypatch,
            capfd,
        )
        assert code == EXIT_NO_ACTION
        assert json.loads(out) is None


# ---------------------------------------------------------------------------
# The MariaDB-only reorganize verb
# ---------------------------------------------------------------------------


class TestReorganize:
    _ARGV = [
        "partition",
        "reorganize",
        "--table",
        "orders",
        "--name",
        "p0",
        "--definition",
        "p1=100",
        "--definition",
        "p2=MAXVALUE",
    ]

    def _run(self, parser, argv, backend, monkeypatch):
        """Drive the verb with an explicit stream.

        ``_run_reorganize``'s ``out`` default binds ``sys.stdout`` at import
        time, so a pytest capture fixture cannot see it; passing the stream
        keeps the assertions about the command's own output.
        """
        args = parser.parse_args(argv)
        monkeypatch.setattr(mod._ADAPTER, "open_backend", lambda parsed: backend)
        out = io.StringIO()
        code = mod._run_reorganize(args, mod._ADAPTER, out=out)
        return code, out.getvalue()

    def test_plan_renders_without_executing(self, parser, monkeypatch):
        backend = _Backend()
        code, out = self._run(parser, [*self._ARGV, "--format", "json"], backend, monkeypatch)
        payload = json.loads(out)
        assert code == EXIT_USAGE
        assert payload["operation"] == "reorganize"
        assert payload["applied"] is False
        assert payload["sql"]["sql"] == (
            "ALTER TABLE `orders` REORGANIZE PARTITION `p0` INTO "
            "(PARTITION `p1` VALUES LESS THAN (100), PARTITION `p2` VALUES LESS THAN (MAXVALUE))"
        )
        assert backend.executed == []

    def test_apply_yes_executes(self, parser, monkeypatch):
        backend = _Backend()
        code, out = self._run(
            parser, [*self._ARGV, "--yes", "--format", "json"], backend, monkeypatch
        )
        payload = json.loads(out)
        assert code == EXIT_ACTION
        assert payload["applied"] is True
        assert backend.executed == [
            (
                "ALTER TABLE `orders` REORGANIZE PARTITION `p0` INTO "
                "(PARTITION `p1` VALUES LESS THAN (100), PARTITION `p2` VALUES LESS THAN (MAXVALUE))",
                (),
            )
        ]

    def test_table_output_says_whether_it_was_applied(self, parser, monkeypatch):
        code, out = self._run(parser, self._ARGV, _Backend(), monkeypatch)
        assert code == EXIT_USAGE
        assert "reorganize: orders" in out
        assert "  SQL: ALTER TABLE `orders` REORGANIZE PARTITION `p0` INTO " in out
        assert "not applied: pass --yes to execute the statement" in out

    def test_several_names_render_as_a_name_list(self, parser, monkeypatch):
        code, out = self._run(
            parser,
            [
                "partition",
                "reorganize",
                "--table",
                "orders",
                "--name",
                "p0",
                "--name",
                "p1",
                "--definition",
                "p2=100",
                "--format",
                "json",
            ],
            _Backend(),
            monkeypatch,
        )
        assert code == EXIT_USAGE
        assert "REORGANIZE PARTITION `p0`, `p1` INTO" in json.loads(out)["sql"]["sql"]

    def test_execution_failure_is_reported(self, parser, monkeypatch):
        backend = _Backend()
        backend.execution_error = RuntimeError("boom")
        code, out = self._run(parser, [*self._ARGV, "--yes"], backend, monkeypatch)
        assert code == EXIT_EXECUTION
        assert "execution failed: boom" in out

    def test_handle_translates_the_code(self, parser, monkeypatch, capfd):
        code, _, _ = _invoke(parser, self._ARGV, _Backend(), monkeypatch, capfd)
        assert code == EXIT_USAGE
