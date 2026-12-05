# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_partition_suggestions.py
"""Contract tests for MariaDB's eight partition lifecycle suggestions.

The dialect must answer all eight backend-suggestion protocols with real
expression nodes (or an explicit ``False``/``None`` tri-state), and the
expressions must be MariaDB-owned nodes that render through the dialect.
"""

import dataclasses

import pytest
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import (
    BaseExpression,
    Column,
    DropTableStatement,
)
from rhosocial.activerecord.backend.expression.statements import (
    PartitionByHashClause,
    PartitionByListClause,
    PartitionByRangeClause,
    PartitionDefinitionExpression,
    SubpartitionDefinitionExpression,
)
from rhosocial.activerecord.backend.suggestion import (
    PartitionAddSuggestion,
    PartitionBuildSuggestion,
    PartitionDropSuggestion,
    PartitionMergeSuggestion,
    PartitionProperty,
    PartitionRequest,
    PartitionRetentionSuggestion,
    PartitionSplitSuggestion,
    PartitionStrategy,
    PartitionSubpartition,
    PartitionTableAlterSuggestion,
    PartitionTableDropSuggestion,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    PartitionAddSuggestionSupport,
    PartitionBuildSuggestionSupport,
    PartitionDropSuggestionSupport,
    PartitionMergeSuggestionSupport,
    PartitionRetentionSuggestionSupport,
    PartitionSplitSuggestionSupport,
    PartitionTableAlterSuggestionSupport,
    PartitionTableDropSuggestionSupport,
)
from rhosocial.activerecord.base.derivation import (
    partition_suggestion_operations,
    partition_suggestion_outcome,
)

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression.operators.partition import (
    MariaDBAddPartitionExpression,
    MariaDBCoalescePartitionExpression,
    MariaDBDropPartitionExpression,
    MariaDBRemovePartitioningExpression,
    MariaDBReorganizePartitionExpression,
)
from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
    MariaDBPartitionByHash,
    MariaDBPartitionByKey,
    MariaDBPartitionByList,
    MariaDBPartitionByListColumns,
    MariaDBPartitionByRange,
    MariaDBPartitionByRangeColumns,
    MariaDBPartitionValue,
    MariaDBSubpartitionClause,
    MariaDBSubpartitionStrategy,
)


@dataclasses.dataclass(frozen=True)
class _Plan:
    """Minimal caller-owned plan double; converted into a request by ``_request``."""

    table: str
    definitions: tuple
    cutoff: object = None
    keys: tuple = ()
    partition: str = "p0"
    into: tuple = ()
    count: int = 1


#: (method suffix, protocol, suggestion dataclass, renderer intent)
POINTS = (
    ("build", PartitionBuildSuggestionSupport, PartitionBuildSuggestion, "build"),
    (
        "table_drop",
        PartitionTableDropSuggestionSupport,
        PartitionTableDropSuggestion,
        "table_drop",
    ),
    (
        "table_alter",
        PartitionTableAlterSuggestionSupport,
        PartitionTableAlterSuggestion,
        "table_alter",
    ),
    ("add", PartitionAddSuggestionSupport, PartitionAddSuggestion, "add"),
    ("drop", PartitionDropSuggestionSupport, PartitionDropSuggestion, "drop"),
    ("split", PartitionSplitSuggestionSupport, PartitionSplitSuggestion, "split"),
    ("merge", PartitionMergeSuggestionSupport, PartitionMergeSuggestion, "merge"),
    (
        "retention",
        PartitionRetentionSuggestionSupport,
        PartitionRetentionSuggestion,
        "retention",
    ),
)

RANGE_PLAN_KINDS = (PartitionStrategy.RANGE, PartitionStrategy.RANGE_COLUMNS)
HASH_PLAN_KINDS = (
    PartitionStrategy.HASH,
    PartitionStrategy.LINEAR_HASH,
    PartitionStrategy.KEY,
    PartitionStrategy.LINEAR_KEY,
)
ALL_KINDS = (
    PartitionStrategy.RANGE,
    PartitionStrategy.RANGE_COLUMNS,
    PartitionStrategy.LIST,
    PartitionStrategy.LIST_COLUMNS,
    PartitionStrategy.HASH,
    PartitionStrategy.LINEAR_HASH,
    PartitionStrategy.KEY,
    PartitionStrategy.LINEAR_KEY,
)


def _dialect():
    return MariaDBDialect()


def _plan(dialect, kind="RANGE"):
    """Build a small real RANGE plan; LIST/HASH share its definitions/tail."""
    if kind in (PartitionStrategy.LIST, PartitionStrategy.LIST_COLUMNS):
        definitions = (
            PartitionDefinitionExpression(
                dialect, "p_east", in_values=(MariaDBPartitionValue(dialect, "east"),)
            ),
            PartitionDefinitionExpression(
                dialect, "p_west", in_values=(MariaDBPartitionValue(dialect, "west"),)
            ),
        )
    else:
        definitions = (
            PartitionDefinitionExpression(
                dialect, "p0", less_than=(MariaDBPartitionValue(dialect, 10),)
            ),
            PartitionDefinitionExpression(
                dialect, "p1", less_than=(MariaDBPartitionValue(dialect, 20),)
            ),
        )
    keys = (Column(dialect, "id"),)
    return _Plan("events", definitions, keys=keys, into=definitions)


def _strategy(dialect, word):
    """Build the strategy value a request carries for ``word``.

    RANGE/LIST/HASH also exercise the core clause nodes, which carry the same
    word; MariaDB's other five spellings travel as ``PartitionStrategy``
    members. A word the vocabulary does not names stays the bare word it is,
    which is what the unknown-strategy probes hand to the suggestion.
    """
    keys = (Column(dialect, "id"),)
    if word == "RANGE":
        return PartitionByRangeClause(dialect, keys)
    if word == "LIST":
        return PartitionByListClause(dialect, keys)
    if word == "HASH":
        return PartitionByHashClause(dialect, keys)
    try:
        return PartitionStrategy(word)
    except ValueError:
        return word


def _request(name, strategy, plan):
    """Build the explicit request for ``name`` from the plan-shaped double.

    The lifecycle suggestions take one ``PartitionRequest``; this adapter copies
    the fields each verb accepts, mapping the double's ``partition``/``into``
    spellings onto the request's ``source``/``target``.
    """
    if plan is None:
        return getattr(PartitionRequest, f"for_{name}")(strategy)
    names = tuple(definition.name for definition in plan.definitions)
    if name == "build":
        return PartitionRequest.for_build(strategy, keys=plan.keys, definitions=plan.definitions)
    if name == "add":
        return PartitionRequest.for_add(strategy, table=plan.table, definitions=plan.definitions)
    if name == "drop":
        return PartitionRequest.for_drop(strategy, table=plan.table, names=names)
    if name == "split":
        return PartitionRequest.for_split(
            strategy, table=plan.table, source=plan.partition, target=plan.into
        )
    if name == "merge":
        return PartitionRequest.for_merge(
            strategy, table=plan.table, source=plan.partition, target=plan.into
        )
    if name == "retention":
        return PartitionRequest.for_retention(
            strategy, table=plan.table, definitions=plan.definitions, cutoff=plan.cutoff
        )
    if name == "table_alter":
        return PartitionRequest.for_table_alter(strategy, table=plan.table, count=plan.count)
    return PartitionRequest.for_table_drop(strategy, table=plan.table)


def _suggest(dialect, name, strategy, plan):
    node = _strategy(dialect, strategy) if isinstance(strategy, str) else strategy
    return getattr(dialect, f"suggest_partition_{name}")(_request(name, node, plan))


def test_dialect_satisfies_all_eight_protocols():
    dialect = _dialect()
    for _, protocol, _, _ in POINTS:
        assert isinstance(dialect, protocol)


def test_suggestions_accept_a_strategy_clause_node():
    dialect = _dialect()
    strategy = PartitionByRangeClause(dialect, [Column(dialect, "id")])
    plan = _plan(dialect)
    for name, _, suggestion_type, _ in POINTS:
        assert isinstance(_suggest(dialect, name, strategy, plan), suggestion_type)


def test_suggestion_values_are_frozen_tri_state():
    for _, _, suggestion_type, _ in POINTS:
        value = suggestion_type()
        assert dataclasses.is_dataclass(value)
        assert value.operations is None
        assert suggestion_type(False).operations is False
        try:
            value.operations = False  # type: ignore[misc]
        except dataclasses.FrozenInstanceError:
            pass
        else:
            raise AssertionError(f"{suggestion_type.__name__} must be frozen")


def test_each_point_returns_its_own_suggestion_type():
    dialect = _dialect()
    plan = _plan(dialect)
    for name, _, suggestion_type, _ in POINTS:
        assert isinstance(_suggest(dialect, name, "RANGE", plan), suggestion_type)


def test_build_returns_real_clause_for_every_mariaDB_strategy():
    dialect = _dialect()
    expected = {
        PartitionStrategy.RANGE: MariaDBPartitionByRange,
        PartitionStrategy.RANGE_COLUMNS: MariaDBPartitionByRangeColumns,
        PartitionStrategy.LIST: MariaDBPartitionByList,
        PartitionStrategy.LIST_COLUMNS: MariaDBPartitionByListColumns,
        PartitionStrategy.HASH: MariaDBPartitionByHash,
        PartitionStrategy.LINEAR_HASH: MariaDBPartitionByHash,
        PartitionStrategy.KEY: MariaDBPartitionByKey,
        PartitionStrategy.LINEAR_KEY: MariaDBPartitionByKey,
    }
    for strategy, clause_type in expected.items():
        plan = _plan(dialect, strategy)
        operations = _suggest(dialect, "build", strategy, plan).operations
        assert isinstance(operations, tuple) and len(operations) == 1
        assert isinstance(operations[0], clause_type)
        sql, _ = operations[0].to_sql()
        assert "PARTITION BY" in sql


def test_build_returns_false_for_unknown_strategy():
    assert _suggest(_dialect(), "build", "NOT A STRATEGY", None).operations is False


# --- subpartition declarations ---------------------------------------------


RANGE_LIST_KINDS = (
    PartitionStrategy.RANGE,
    PartitionStrategy.RANGE_COLUMNS,
    PartitionStrategy.LIST,
    PartitionStrategy.LIST_COLUMNS,
)


def _build_subpartition_request(dialect, parent, sub, **kwargs):
    """A build request whose parent strategy carries one subpartition."""
    return PartitionRequest.for_build(
        parent,
        keys=(Column(dialect, "created_at"),),
        definitions=_plan(dialect, parent).definitions,
        subpartition=sub,
        **kwargs,
    )


@pytest.mark.parametrize("parent", RANGE_LIST_KINDS)
def test_build_appends_the_subpartition_clause_for_range_and_list_parents(parent):
    dialect = _dialect()
    sub = PartitionSubpartition(strategy=PartitionStrategy.HASH, keys=("tenant_id",), count=2)
    suggestion = dialect.suggest_partition_build(_build_subpartition_request(dialect, parent, sub))
    assert isinstance(suggestion.operations, tuple) and len(suggestion.operations) == 1
    clause = suggestion.operations[0]
    assert isinstance(clause.subpartition_by, MariaDBSubpartitionClause)
    assert clause.subpartition_by.strategy is MariaDBSubpartitionStrategy.HASH
    sql, _ = clause.to_sql()
    assert f"PARTITION BY {parent.value}" in sql
    assert "SUBPARTITION BY HASH (`tenant_id`) SUBPARTITIONS 2" in sql


def test_build_appends_a_key_subpartition_clause():
    dialect = _dialect()
    sub = PartitionSubpartition(strategy=PartitionStrategy.KEY, keys=("tenant_id",), count=2)
    suggestion = dialect.suggest_partition_build(
        _build_subpartition_request(dialect, PartitionStrategy.RANGE, sub)
    )
    sql, _ = suggestion.operations[0].to_sql()
    assert "SUBPARTITION BY KEY (`tenant_id`) SUBPARTITIONS 2" in sql


def test_build_without_a_subpartition_has_no_subpartition_clause():
    dialect = _dialect()
    suggestion = _suggest(dialect, "build", PartitionStrategy.RANGE, _plan(dialect))
    sql, _ = suggestion.operations[0].to_sql()
    assert "SUBPARTITION" not in sql


@pytest.mark.parametrize(
    "parent",
    (
        PartitionStrategy.HASH,
        PartitionStrategy.LINEAR_HASH,
        PartitionStrategy.KEY,
        PartitionStrategy.LINEAR_KEY,
    ),
)
def test_build_refuses_a_subpartition_on_a_hash_or_key_parent(parent):
    dialect = _dialect()
    sub = PartitionSubpartition(strategy=PartitionStrategy.HASH, keys=("tenant_id",), count=2)
    suggestion = dialect.suggest_partition_build(_build_subpartition_request(dialect, parent, sub))
    assert suggestion.operations is False
    assert "RANGE or LIST" in suggestion.reason


def test_build_refuses_a_subpartition_without_server_support(monkeypatch):
    dialect = _dialect()
    monkeypatch.setattr(dialect, "supports_subpartitioning", lambda: False)
    sub = PartitionSubpartition(strategy=PartitionStrategy.HASH, keys=("tenant_id",), count=2)
    suggestion = dialect.suggest_partition_build(
        _build_subpartition_request(dialect, PartitionStrategy.RANGE, sub)
    )
    assert suggestion.operations is False
    assert "subpartitioning" in suggestion.reason


@pytest.mark.parametrize("keys", ((), ("tenant_id", "region")))
def test_build_subpartition_keys_are_the_declared_column_list(keys):
    dialect = _dialect()
    sub = PartitionSubpartition(strategy=PartitionStrategy.HASH, keys=keys, count=2)
    suggestion = dialect.suggest_partition_build(
        _build_subpartition_request(dialect, PartitionStrategy.LIST, sub)
    )
    if not keys:
        assert suggestion.operations is False
        assert "at least one key" in suggestion.reason
        return
    assert suggestion.operations is not False
    sql, _ = suggestion.operations[0].to_sql()
    assert "SUBPARTITION BY HASH (`tenant_id`, `region`)" in sql
    assert "SUBPARTITIONS 2" in sql


def test_build_carries_the_subpartition_definitions_onto_the_clause():
    dialect = _dialect()
    sub = PartitionSubpartition(
        strategy=PartitionStrategy.HASH,
        keys=("tenant_id",),
        count=2,
        definitions=(SubpartitionDefinitionExpression(dialect, name="sp0"),),
    )
    suggestion = dialect.suggest_partition_build(
        _build_subpartition_request(dialect, PartitionStrategy.RANGE, sub)
    )
    assert [d.name for d in suggestion.operations[0].subpartition_by.definitions] == ["sp0"]


def test_build_hands_a_unsupported_subpartition_strategy_to_the_formatter():
    """A RANGE/LIST subpartition reaches the clause and is refused by name.

    The suggestion builds the node; which strategies MariaDB spells is the
    formatter's gate, so the refusal is the documented ``UnsupportedFeatureError``
    rather than a silently downgraded clause.
    """
    dialect = _dialect()
    sub = PartitionSubpartition(strategy=PartitionStrategy.RANGE, keys=("tenant_id",), count=2)
    suggestion = dialect.suggest_partition_build(
        _build_subpartition_request(dialect, PartitionStrategy.RANGE, sub)
    )
    assert isinstance(suggestion.operations[0].subpartition_by, MariaDBSubpartitionClause)
    with pytest.raises(UnsupportedFeatureError, match="SUBPARTITION BY RANGE"):
        suggestion.operations[0].to_sql()


def test_the_subpartition_property_is_reported_only_when_carried():
    dialect = _dialect()
    sub = PartitionSubpartition(strategy=PartitionStrategy.HASH, keys=("tenant_id",), count=2)
    requested = (
        PartitionProperty.STRATEGY,
        PartitionProperty.KEYS,
        PartitionProperty.DEFINITIONS,
        PartitionProperty.COUNT,
        PartitionProperty.SUBPARTITION,
    )
    carried = dialect.suggest_partition_build(
        _build_subpartition_request(dialect, PartitionStrategy.RANGE, sub, requested=requested)
    )
    reports = {report.name: report for report in carried.property_reports}
    assert set(reports) == set(requested)
    assert reports[PartitionProperty.SUBPARTITION].honoured is True

    refused = dialect.suggest_partition_build(
        _build_subpartition_request(dialect, PartitionStrategy.HASH, sub, requested=requested)
    )
    reports = {report.name: report for report in refused.property_reports}
    assert set(reports) == set(requested)
    assert reports[PartitionProperty.SUBPARTITION].honoured is False
    assert reports[PartitionProperty.SUBPARTITION].reason == refused.reason


def test_table_drop_unpartitions_then_drops_table():
    dialect = _dialect()
    operations = _suggest(dialect, "table_drop", "RANGE", _plan(dialect)).operations
    assert isinstance(operations, tuple) and len(operations) == 2
    assert isinstance(operations[0], MariaDBRemovePartitioningExpression)
    assert isinstance(operations[1], DropTableStatement)
    sql, _ = operations[0].to_sql()
    assert "REMOVE PARTITIONING" in sql
    sql, _ = operations[1].to_sql()
    assert "DROP TABLE" in sql


def test_table_alter_uses_coalesce_for_hash_and_remove_for_range():
    dialect = _dialect()
    plan = _plan(dialect)
    for strategy in HASH_PLAN_KINDS:
        operations = _suggest(dialect, "table_alter", strategy, plan).operations
        assert isinstance(operations, tuple) and len(operations) == 1
        assert isinstance(operations[0], MariaDBCoalescePartitionExpression)
    for strategy in RANGE_PLAN_KINDS + ("LIST", "LIST COLUMNS"):
        operations = _suggest(dialect, "table_alter", strategy, plan).operations
        assert isinstance(operations, tuple) and len(operations) == 1
        assert isinstance(operations[0], MariaDBRemovePartitioningExpression)
    assert _suggest(dialect, "table_alter", "NOT A STRATEGY", plan).operations is False


def test_add_drop_split_return_their_real_statements():
    dialect = _dialect()
    plan = _plan(dialect)
    add = _suggest(dialect, "add", "RANGE", plan).operations
    drop = _suggest(dialect, "drop", "RANGE", plan).operations
    split = _suggest(dialect, "split", "RANGE", plan).operations
    assert isinstance(add, tuple) and isinstance(add[0], MariaDBAddPartitionExpression)
    assert isinstance(drop, tuple) and isinstance(drop[0], MariaDBDropPartitionExpression)
    assert isinstance(split, tuple) and isinstance(split[0], MariaDBReorganizePartitionExpression)
    assert "ADD PARTITION" in add[0].to_sql()[0]
    assert "DROP PARTITION" in drop[0].to_sql()[0]
    assert "REORGANIZE PARTITION" in split[0].to_sql()[0]


def test_merge_is_explicitly_unsupported():
    dialect = _dialect()
    for strategy in ALL_KINDS:
        assert _suggest(dialect, "merge", strategy, _plan(dialect)).operations is False


def test_retention_requires_a_cutoff_and_drops_only_expired_partitions():
    dialect = _dialect()
    plan = _plan(dialect)  # p0 less_than 10, p1 less_than 20

    # No cutoff: refuse, never drop every bounded partition.
    assert _suggest(dialect, "retention", "RANGE", plan).operations is False

    # cutoff 15 -> only p0 (bound 10) is expired.
    plan_with_cutoff = dataclasses.replace(plan, cutoff=15)
    operations = _suggest(dialect, "retention", "RANGE", plan_with_cutoff).operations
    assert isinstance(operations, tuple) and len(operations) == 1
    assert [op.partitions for op in operations] == [["p0"]]

    # cutoff 25 -> both expired.
    plan_all = dataclasses.replace(plan, cutoff=25)
    operations = _suggest(dialect, "retention", "RANGE", plan_all).operations
    assert len(operations) == 2
    assert [op.partitions for op in operations] == [["p0"], ["p1"]]

    for strategy in (PartitionStrategy.LIST, PartitionStrategy.LIST_COLUMNS) + HASH_PLAN_KINDS:
        assert (
            _suggest(dialect, "retention", strategy, _plan(dialect, strategy)).operations is False
        )


def test_false_states_are_explicit_for_unsupported_strategies():
    dialect = _dialect()
    for name, _, _, _ in POINTS:
        if name == "table_drop":
            continue
        assert _suggest(dialect, name, "WRONG", _plan(dialect)).operations is False


def test_renderer_parts_collect_the_real_expressions():
    dialect = _dialect()
    # A cutoff makes retention produce real expired-partition drops.
    plan = dataclasses.replace(_plan(dialect), cutoff=25)
    for name, _, _, intent in POINTS:
        request = _request(name, _strategy(dialect, "RANGE"), plan)
        result = partition_suggestion_operations(dialect, intent, request)
        if name == "merge":
            assert result is None
            continue
        assert isinstance(result, list) and result
        assert all(isinstance(expr, BaseExpression) for expr in result)


def test_build_expression_carries_plan_keys_and_definitions():
    dialect = _dialect()
    plan = _plan(dialect)
    clause = _suggest(dialect, "build", "RANGE", plan).operations[0]
    assert [key.to_sql() for key in clause.keys] == [Column(dialect, "id").to_sql()]
    assert [definition.name for definition in clause.partitions] == ["p0", "p1"]


def test_missing_plan_details_refuse_instead_of_inventing_ddl():
    """No fabricated table, key, source partition or target definitions."""
    dialect = _dialect()
    plan = _plan(dialect)

    keyless = dataclasses.replace(plan, keys=())
    refused = _suggest(dialect, "build", "RANGE", keyless)
    assert refused.operations is False
    assert refused.reason

    nameless = dataclasses.replace(plan, table=None)
    for name in ("add", "drop", "split", "retention", "table_alter", "table_drop"):
        refused = _suggest(dialect, name, "RANGE", nameless)
        assert refused.operations is False, name
        assert refused.reason, name

    no_source = dataclasses.replace(plan, partition=None)
    refused = _suggest(dialect, "split", "RANGE", no_source)
    assert refused.operations is False
    assert refused.reason

    no_target = dataclasses.replace(plan, into=())
    refused = _suggest(dialect, "split", "RANGE", no_target)
    assert refused.operations is False
    assert refused.reason


def test_unsupported_strategies_and_merge_explain_the_refusal():
    dialect = _dialect()
    plan = _plan(dialect)

    build = _suggest(dialect, "build", "NOT A STRATEGY", plan)
    assert build.operations is False
    assert "unsupported" in build.reason

    merge = _suggest(dialect, "merge", "RANGE", plan)
    assert merge.operations is False
    assert "MERGE PARTITION" in merge.reason

    no_cutoff = _suggest(dialect, "retention", "RANGE", plan)
    assert no_cutoff.operations is False
    assert "cutoff" in no_cutoff.reason


def test_every_lifecycle_answer_reports_the_properties_it_checked():
    dialect = _dialect()
    plan = _plan(dialect)
    # The intent constructors' default ``requested`` sets, per verb.
    expected = {
        "build": (
            PartitionProperty.STRATEGY,
            PartitionProperty.KEYS,
            PartitionProperty.DEFINITIONS,
            PartitionProperty.COUNT,
        ),
        "add": (PartitionProperty.TABLE, PartitionProperty.DEFINITIONS),
        "drop": (PartitionProperty.TABLE, PartitionProperty.NAMES),
        "split": (PartitionProperty.TABLE, PartitionProperty.SOURCE, PartitionProperty.TARGET),
        "retention": (
            PartitionProperty.STRATEGY,
            PartitionProperty.CUTOFF,
            PartitionProperty.TABLE,
            PartitionProperty.DEFINITIONS,
        ),
        "table_alter": (
            PartitionProperty.TABLE,
            PartitionProperty.STRATEGY,
            PartitionProperty.COUNT,
            PartitionProperty.MODE,
        ),
        "table_drop": (PartitionProperty.TABLE,),
        "merge": (
            PartitionProperty.STRATEGY,
            PartitionProperty.TABLE,
            PartitionProperty.SOURCE,
            PartitionProperty.TARGET,
        ),
    }
    strategy = _strategy(dialect, "RANGE")
    for name, requested in expected.items():
        request = _request(name, strategy, plan)
        assert request.requested == requested, name
        suggestion = getattr(dialect, f"suggest_partition_{name}")(request)
        reported = {report.name for report in suggestion.property_reports}
        assert reported == set(requested), name
        outcome = partition_suggestion_outcome(dialect, name, request)
        assert outcome.reports_cover(requested), name


def test_property_reports_follow_a_narrowed_request():
    """A caller-narrowed ``requested`` is reported exactly, never the default."""
    dialect = _dialect()
    plan = _plan(dialect)
    narrowed = (PartitionProperty.TABLE, PartitionProperty.NAMES)
    request = PartitionRequest.for_drop(
        _strategy(dialect, "RANGE"),
        table=plan.table,
        names=tuple(definition.name for definition in plan.definitions),
        requested=narrowed,
    )
    suggestion = dialect.suggest_partition_drop(request)
    assert [report.name for report in suggestion.property_reports] == list(narrowed)
