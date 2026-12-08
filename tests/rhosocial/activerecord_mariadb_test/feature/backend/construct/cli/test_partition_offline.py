# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/cli/test_partition_offline.py
"""Offline contract for the MariaDB ``partition`` CLI adapter.

No server is reached: the backend factory returns an unconnected
:class:`MariaDBBackend`, dialect adaptation is a no-op, and the metadata read
is stubbed out. What is pinned is the parser surface, the adapter's value
factories, and the shared command's rendering against MariaDB's dialect.
"""

from __future__ import annotations

import argparse
import io
import json

import pytest
from rhosocial.activerecord.backend.cli import partition as partition_cli

from rhosocial.activerecord.backend.impl.mariadb.backend import MariaDBBackend
from rhosocial.activerecord.backend.impl.mariadb.cli import COMMAND_NAMES
from rhosocial.activerecord.backend.impl.mariadb.cli import partition as mod


@pytest.fixture
def backend(monkeypatch):
    """An unconnected MariaDB backend that never reaches the network."""
    instance = MariaDBBackend(database="scratch")
    monkeypatch.setattr(instance, "introspect_and_adapt", lambda: None)
    return instance


@pytest.fixture
def parser(monkeypatch, backend):
    """The real MariaDB CLI parser, with connection and metadata seams cut."""
    monkeypatch.setattr(mod, "create_backend", lambda args: backend)
    monkeypatch.setattr(
        partition_cli,
        "_read_state",
        lambda adapter, backend, table, include_stats=False: None,
    )
    root = argparse.ArgumentParser()
    subparsers = root.add_subparsers(dest="command", required=True)
    mod.create_parser(subparsers)
    return root


def _run(parser, argv):
    """Parse ``argv`` and run the shared dispatcher, capturing its output."""
    args = parser.parse_args(argv)
    out = io.StringIO()
    code = partition_cli.run(args, mod._ADAPTER, out=out)
    return code, out.getvalue()


# ---------------------------------------------------------------------------
# parser registration
# ---------------------------------------------------------------------------


def test_partition_is_a_registered_command(parser):
    assert "partition" in COMMAND_NAMES
    args = parser.parse_args(["partition", "status"])
    assert args.command == "partition"
    assert args.partition_command == "status"


def test_reorganize_extension_verb_is_registered(parser):
    args = parser.parse_args(
        [
            "partition",
            "reorganize",
            "--table",
            "events",
            "--name",
            "p0",
            "--definition",
            "p0a=100",
        ]
    )
    assert args.partition_command == "reorganize"
    assert args.name == ["p0"]
    assert args.definition == ["p0a=100"]


# ---------------------------------------------------------------------------
# status / plan
# ---------------------------------------------------------------------------


def test_status_lists_every_operation(parser):
    code, output = _run(parser, ["partition", "status"])
    assert code == partition_cli.EXIT_ACTION
    assert "dialect: MariaDB" in output
    for operation in partition_cli.PartitionOperation:
        assert operation.value in output


def test_a_valued_plan_renders_mariadb_ddl(parser):
    code, output = _run(
        parser,
        [
            "partition",
            "plan",
            "--table",
            "events",
            "--op",
            "add",
            "--strategy",
            "RANGE",
            "--definition",
            "p1=100",
        ],
    )
    assert code == partition_cli.EXIT_ACTION
    assert "ALTER TABLE" in output
    assert "ADD PARTITION" in output
    assert "VALUES LESS THAN (100)" in output


def test_a_structurally_absent_operation_is_not_a_refusal(parser):
    code, output = _run(
        parser,
        [
            "partition",
            "plan",
            "--table",
            "events",
            "--op",
            "merge",
            "--strategy",
            "RANGE",
        ],
    )
    assert code == partition_cli.EXIT_ABSENT
    assert "structurally absent" in output


def test_json_plan_keeps_the_common_envelope(parser):
    code, output = _run(
        parser,
        [
            "partition",
            "plan",
            "--table",
            "events",
            "--op",
            "add",
            "--strategy",
            "RANGE",
            "--definition",
            "p1=100",
            "--format",
            "json",
        ],
    )
    assert code == partition_cli.EXIT_ACTION
    payload = json.loads(output)
    assert payload["operation"] == "add"
    assert payload["table"] == "events"
    assert payload["implemented"] is True
    assert payload["status"] == "satisfied"
    assert payload["state"] == "valued"
    assert payload["sql"][0]["sql"].startswith("ALTER TABLE")
    assert payload["sql"][0]["params"] == []
    assert payload["alternatives"] == []
    assert isinstance(payload["property_reports"], list)


def test_apply_without_confirmation_does_not_execute(parser, backend, monkeypatch):
    executed = []
    monkeypatch.setattr(backend, "execute", lambda *a, **k: executed.append(a))

    code, output = _run(
        parser,
        [
            "partition",
            "apply",
            "--table",
            "events",
            "--op",
            "add",
            "--strategy",
            "RANGE",
            "--definition",
            "p1=100",
        ],
    )
    assert code == partition_cli.EXIT_USAGE
    assert "pass --yes" in output
    assert executed == []


# ---------------------------------------------------------------------------
# adapter value factories
# ---------------------------------------------------------------------------


def test_definition_defaults_to_a_less_than_bound(backend):
    definition = mod._ADAPTER.make_definition(backend.dialect, "p1=100")
    assert definition.name == "p1"
    assert definition.in_values is None
    assert [value.value for value in definition.less_than] == [100]


def test_definition_reads_an_in_list(backend):
    definition = mod._ADAPTER.make_definition(backend.dialect, "p1=IN:east,west")
    assert definition.less_than is None
    assert [value.value for value in definition.in_values] == ["east", "west"]


def test_definition_reads_a_multi_column_bound(backend):
    definition = mod._ADAPTER.make_definition(backend.dialect, "p1=LT:100,east")
    assert [value.value for value in definition.less_than] == [100, "east"]


def test_definition_reads_maxvalue(backend):
    definition = mod._ADAPTER.make_definition(backend.dialect, "p1=MAXVALUE")
    assert len(definition.less_than) == 1
    assert definition.less_than[0].to_sql() == ("MAXVALUE", ())


def test_definition_keeps_a_quoted_number_a_string(backend):
    definition = mod._ADAPTER.make_definition(backend.dialect, "p1='007'")
    assert [value.value for value in definition.less_than] == ["007"]


def test_a_definition_without_a_name_is_refused(backend):
    with pytest.raises(ValueError, match="NAME=VALUE"):
        mod._ADAPTER.make_definition(backend.dialect, "=100")


def test_subpartition_declaration(backend):
    spec = mod._ADAPTER.make_subpartition(backend.dialect, "HASH:id,region:4")
    assert spec.strategy.value == "HASH"
    assert spec.count == 4
    assert [key.name for key in spec.keys] == ["id", "region"]


def test_an_unknown_subpartition_strategy_is_refused(backend):
    with pytest.raises(ValueError, match="unknown subpartition strategy"):
        mod._ADAPTER.make_subpartition(backend.dialect, "RANGE:id:4")


# ---------------------------------------------------------------------------
# table resolution
# ---------------------------------------------------------------------------


def test_a_qualified_table_lands_in_the_catalog_for_ddl(backend):
    args = argparse.Namespace(
        table="shop.events", catalog=None, schema=None, partition_command="plan"
    )
    table = mod._ADAPTER.resolve_table(backend, args)
    assert table.catalog_name == "shop"
    assert table.schema_name is None
    assert table.to_sql()[0] == "`shop`.`events`"


def test_a_qualified_table_lands_in_the_schema_for_metadata(backend):
    args = argparse.Namespace(
        table="shop.events", catalog=None, schema=None, partition_command="list"
    )
    table = mod._ADAPTER.resolve_table(backend, args)
    assert table.schema_name == "shop"
    assert table.catalog_name is None


def test_catalog_override_conflicting_with_the_name_is_refused(backend):
    args = argparse.Namespace(
        table="shop.events", catalog="other", schema=None, partition_command="plan"
    )
    with pytest.raises(ValueError, match="names database"):
        mod._ADAPTER.resolve_table(backend, args)


def test_schema_is_refused_because_mariadb_has_none(backend):
    args = argparse.Namespace(table="events", catalog=None, schema="shop", partition_command="plan")
    with pytest.raises(ValueError, match="no inner schema"):
        mod._ADAPTER.resolve_table(backend, args)


# ---------------------------------------------------------------------------
# the MariaDB-only reorganize verb
# ---------------------------------------------------------------------------


def test_reorganize_renders_the_vendor_mechanism(parser):
    args = parser.parse_args(
        [
            "partition",
            "reorganize",
            "--table",
            "events",
            "--name",
            "p0",
            "--definition",
            "p0a=100",
            "--definition",
            "p0b=MAXVALUE",
        ]
    )
    out = io.StringIO()
    code = mod._run_reorganize(args, mod._ADAPTER, out=out)
    text = out.getvalue()
    assert code == partition_cli.EXIT_USAGE
    assert "REORGANIZE PARTITION" in text
    assert "VALUES LESS THAN (100)" in text
    assert "VALUES LESS THAN (MAXVALUE)" in text
    assert "pass --yes" in text


def test_reorganize_json_output_is_a_clean_envelope(parser):
    args = parser.parse_args(
        [
            "partition",
            "reorganize",
            "--table",
            "events",
            "--name",
            "p0",
            "--definition",
            "p0a=100",
            "--format",
            "json",
        ]
    )
    out = io.StringIO()
    code = mod._run_reorganize(args, mod._ADAPTER, out=out)
    assert code == partition_cli.EXIT_USAGE
    payload = json.loads(out.getvalue())
    assert payload["operation"] == "reorganize"
    assert payload["table"] == "events"
    assert payload["applied"] is False
    assert payload["sql"]["sql"].startswith("ALTER TABLE")
