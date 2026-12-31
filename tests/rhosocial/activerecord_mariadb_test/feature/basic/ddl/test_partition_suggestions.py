# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_partition_suggestions.py
"""Offline contracts for MariaDB's per-operation partition suggestions.

The protocol surface, not a test-side support list, decides which operations a
dialect implements. Every answered operation is checked for the canonical value
shape; valued answers are rendered through MariaDB's own expression nodes.
"""

import dataclasses

import pytest

from rhosocial.activerecord.backend.dialect.capability_surface import snapshot_dialect
from rhosocial.activerecord.backend.expression import Column
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    PartitionDefinitionExpression,
)
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression.operators.partition import (
    MariaDBAddPartitionExpression,
    MariaDBAnalyzePartitionExpression,
    MariaDBCheckPartitionExpression,
    MariaDBCoalescePartitionExpression,
    MariaDBDropPartitionExpression,
    MariaDBExchangePartitionStatement,
    MariaDBOptimizePartitionExpression,
    MariaDBRebuildPartitionExpression,
    MariaDBRemovePartitioningExpression,
    MariaDBReorganizePartitionExpression,
    MariaDBRepairPartitionExpression,
    MariaDBTruncatePartitionExpression,
)
from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
    MariaDBPartitionByHash,
    MariaDBPartitionByKey,
    MariaDBPartitionByList,
    MariaDBPartitionByRange,
    MariaDBPartitionValue,
    MariaDBSubpartitionClause,
)
from rhosocial.activerecord.backend.suggestion import (
    CreateTableRequest,
    CreateTableSuggestion,
    DropTableRequest,
    DropTableSuggestion,
    PartitionAddRequest,
    PartitionAnalyzeRequest,
    PartitionAttachRequest,
    PartitionBuildRequest,
    PartitionCheckRequest,
    PartitionCoalesceRequest,
    PartitionDetachRequest,
    PartitionDropRequest,
    PartitionExchangeRequest,
    PartitionMergeRequest,
    PartitionMoveRequest,
    PartitionOperation,
    PartitionOptimizeRequest,
    PartitionProperty,
    PartitionRebuildRequest,
    PartitionRemovePartitioningRequest,
    PartitionRepairRequest,
    PartitionRetentionRequest,
    PartitionSplitRequest,
    PartitionStrategy,
    PartitionSubAddRequest,
    PartitionSubCoalesceRequest,
    PartitionSubDropRequest,
    PartitionSubExchangeRequest,
    PartitionSubMergeRequest,
    PartitionSubMoveRequest,
    PartitionSubSplitRequest,
    PartitionSubpartition,
    PartitionTableDropRequest,
    PartitionTruncateRequest,
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion import definitions as suggestion_values
from rhosocial.activerecord.backend.suggestion import protocols as suggestion_protocols
from rhosocial.activerecord.backend.suggestion import resolve_partition_suggestion


@pytest.fixture
def dialect():
    return MariaDBDialect(version=(11, 4, 0))


def _suffix(operation):
    return "".join(part.capitalize() for part in operation.value.split("_"))


def _protocol(operation):
    return getattr(suggestion_protocols, f"Partition{_suffix(operation)}SuggestionSupport")


def _range(dialect, name, bound):
    return PartitionDefinitionExpression(
        dialect,
        name=name,
        less_than=(MariaDBPartitionValue(dialect, bound),),
    )


def _fields(dialect, operation):
    table = Table(dialect, "orders")
    definitions = (_range(dialect, "p0", 100), _range(dialect, "p1", 200))
    return {
        PartitionOperation.BUILD: {
            "keys": (Column(dialect, "id"),),
            "definitions": definitions,
        },
        PartitionOperation.ADD: dict(table=table, definitions=(_range(dialect, "p2", 300),)),
        PartitionOperation.DROP: dict(table=table, names=("p0",)),
        PartitionOperation.TRUNCATE: dict(table=table, names=("p0",)),
        PartitionOperation.DETACH: dict(table=table, names=("p0",), target=("plain",)),
        PartitionOperation.ATTACH: dict(table=table, names=("p0",), target=("plain",)),
        PartitionOperation.EXCHANGE: dict(
            table=table, names=("p0",), target=("plain",), validation=True
        ),
        PartitionOperation.SPLIT: dict(
            table=table,
            source="p0",
            target=(_range(dialect, "p0", 100), _range(dialect, "p1", 200)),
        ),
        PartitionOperation.MERGE: dict(table=table, source="p0", target=definitions),
        PartitionOperation.COALESCE: dict(table=table, count=2),
        PartitionOperation.REMOVE_PARTITIONING: dict(table=table),
        PartitionOperation.MOVE: dict(table=table, names=("p0",), destination="fast"),
        PartitionOperation.ANALYZE: dict(table=table, names=("p0",)),
        PartitionOperation.CHECK: dict(table=table, names=("p0",)),
        PartitionOperation.OPTIMIZE: dict(table=table, names=("p0",)),
        PartitionOperation.REBUILD: dict(table=table, names=("p0",)),
        PartitionOperation.REPAIR: dict(table=table, names=("p0",)),
        PartitionOperation.RETENTION: dict(
            table=table,
            definitions=(
                _range(dialect, "p0", "2024-01-01"),
                _range(dialect, "p1", "2024-02-01"),
            ),
            cutoff="2024-02-15",
        ),
        PartitionOperation.TABLE_DROP: dict(table=table),
        PartitionOperation.SUB_SPLIT: dict(table=table, source="p0", target=definitions),
        PartitionOperation.SUB_MERGE: dict(
            table=table, names=("p0", "p1"), target=(_range(dialect, "p01", 200),)
        ),
        PartitionOperation.SUB_ADD: dict(table=table, names=("p0",)),
        PartitionOperation.SUB_DROP: dict(table=table, names=("p0",)),
        PartitionOperation.SUB_MOVE: dict(table=table, names=("p0",)),
        PartitionOperation.SUB_EXCHANGE: dict(table=table, names=("p0",), target=("plain",)),
        PartitionOperation.SUB_COALESCE: dict(table=table, count=2),
    }[operation]


#: operation -> its own request class (one operation, one request).
_REQUEST_CLASSES = {
    PartitionOperation.BUILD: PartitionBuildRequest,
    PartitionOperation.ADD: PartitionAddRequest,
    PartitionOperation.DROP: PartitionDropRequest,
    PartitionOperation.TRUNCATE: PartitionTruncateRequest,
    PartitionOperation.DETACH: PartitionDetachRequest,
    PartitionOperation.ATTACH: PartitionAttachRequest,
    PartitionOperation.EXCHANGE: PartitionExchangeRequest,
    PartitionOperation.SPLIT: PartitionSplitRequest,
    PartitionOperation.MERGE: PartitionMergeRequest,
    PartitionOperation.COALESCE: PartitionCoalesceRequest,
    PartitionOperation.REMOVE_PARTITIONING: PartitionRemovePartitioningRequest,
    PartitionOperation.MOVE: PartitionMoveRequest,
    PartitionOperation.ANALYZE: PartitionAnalyzeRequest,
    PartitionOperation.CHECK: PartitionCheckRequest,
    PartitionOperation.OPTIMIZE: PartitionOptimizeRequest,
    PartitionOperation.REBUILD: PartitionRebuildRequest,
    PartitionOperation.REPAIR: PartitionRepairRequest,
    PartitionOperation.RETENTION: PartitionRetentionRequest,
    PartitionOperation.TABLE_DROP: PartitionTableDropRequest,
    PartitionOperation.SUB_ADD: PartitionSubAddRequest,
    PartitionOperation.SUB_DROP: PartitionSubDropRequest,
    PartitionOperation.SUB_SPLIT: PartitionSubSplitRequest,
    PartitionOperation.SUB_MERGE: PartitionSubMergeRequest,
    PartitionOperation.SUB_MOVE: PartitionSubMoveRequest,
    PartitionOperation.SUB_EXCHANGE: PartitionSubExchangeRequest,
    PartitionOperation.SUB_COALESCE: PartitionSubCoalesceRequest,
}


def _request(dialect, operation, **overrides):
    strategy = (
        PartitionStrategy.HASH
        if operation is PartitionOperation.COALESCE
        else PartitionStrategy.RANGE
    )
    strategy = overrides.pop("strategy", strategy)
    fields = _fields(dialect, operation)
    fields.update(overrides)
    return _REQUEST_CLASSES[operation](strategy, **fields)


def _answer(dialect, operation, **overrides):
    request = _request(dialect, operation, **overrides)
    return getattr(dialect, f"suggest_partition_{operation.value}")(request)


def _sql(answer):
    return " | ".join(node.to_sql()[0] for node in answer.operations)


def _assert_invariants(answer):
    assert dataclasses.is_dataclass(answer)
    assert not hasattr(answer, "reason")
    if answer.state is SuggestionValueState.VALUED:
        assert answer.operations and answer.is_actionable
    else:
        assert answer.operations == () and not answer.is_actionable
    if answer.status is SuggestionAnswerStatus.REFUSED:
        assert answer.state is SuggestionValueState.ABSENT
        assert answer.alternatives
        assert all(isinstance(item, PartitionOperation) for item in answer.alternatives)


# -- capability and protocol surfaces ----------------------------------------


def test_maintenance_capabilities_have_their_own_group(dialect):
    groups = snapshot_dialect(dialect, "mariadb").groups
    assert "supports_add_partition" in groups["mariadb:partition_maintenance"]
    assert "supports_add_partition" not in groups.get("mariadb:partition", {})


@pytest.mark.parametrize("operation", list(PartitionOperation), ids=lambda item: item.value)
def test_protocol_presence_and_resolution_agree(dialect, operation):
    method_name = f"suggest_partition_{operation.value}"
    offered = isinstance(dialect, _protocol(operation))
    assert offered == callable(getattr(dialect, method_name, None)), operation
    request = _REQUEST_CLASSES[operation](PartitionStrategy.RANGE)
    resolution = resolve_partition_suggestion(dialect, request)
    assert resolution.implemented is offered, operation
    if offered:
        assert type(resolution.answer) is getattr(
            suggestion_values, f"Partition{_suffix(operation)}Suggestion"
        )
        _assert_invariants(resolution.answer)
    else:
        assert resolution.answer is None, operation


@pytest.mark.parametrize("operation", list(PartitionOperation), ids=lambda item: item.value)
def test_answer_reports_exactly_the_requested_properties(dialect, operation):
    if not isinstance(dialect, _protocol(operation)):
        assert not hasattr(dialect, f"suggest_partition_{operation.value}")
        return
    request = _request(dialect, operation)
    answer = getattr(dialect, f"suggest_partition_{operation.value}")(request)
    assert answer.reports_cover(request.requested)
    assert {report.name for report in answer.property_reports} == set(request.requested)
    assert all(isinstance(report.honoured, bool) for report in answer.property_reports)
    _assert_invariants(answer)


def test_unrequested_properties_are_not_reported(dialect):
    answer = _answer(
        dialect,
        PartitionOperation.DROP,
        requested=(PartitionProperty.TABLE,),
    )
    assert [report.name for report in answer.property_reports] == [PartitionProperty.TABLE]


# -- real happy paths --------------------------------------------------------


def test_build_returns_real_partition_by_clauses(dialect):
    range_answer = _answer(dialect, PartitionOperation.BUILD)
    assert type(range_answer.operations[0]) is MariaDBPartitionByRange
    assert "PARTITION BY RANGE" in _sql(range_answer)

    list_answer = _answer(dialect, PartitionOperation.BUILD, strategy=PartitionStrategy.LIST)
    assert type(list_answer.operations[0]) is MariaDBPartitionByList

    hash_answer = _answer(
        dialect,
        PartitionOperation.BUILD,
        strategy=PartitionStrategy.HASH,
        keys=(Column(dialect, "id"),),
        definitions=(),
        count=4,
    )
    assert type(hash_answer.operations[0]) is MariaDBPartitionByHash

    key_answer = _answer(
        dialect,
        PartitionOperation.BUILD,
        strategy=PartitionStrategy.KEY,
        keys=(),
        definitions=(),
        count=2,
    )
    assert type(key_answer.operations[0]) is MariaDBPartitionByKey


def test_build_appends_a_subpartition_clause(dialect):
    subpartition = PartitionSubpartition(
        strategy=PartitionStrategy.HASH,
        keys=(Column(dialect, "tenant_id"),),
        count=2,
    )
    answer = _answer(dialect, PartitionOperation.BUILD, subpartition=subpartition)
    assert isinstance(answer.operations[0].subpartition_by, MariaDBSubpartitionClause)
    assert "SUBPARTITION BY HASH" in _sql(answer)


@pytest.mark.parametrize(
    "operation,expression_class,expected",
    [
        (
            PartitionOperation.ADD,
            MariaDBAddPartitionExpression,
            "ALTER TABLE `orders` ADD PARTITION (PARTITION `p2` VALUES LESS THAN (300))",
        ),
        (
            PartitionOperation.DROP,
            MariaDBDropPartitionExpression,
            "ALTER TABLE `orders` DROP PARTITION `p0`",
        ),
        (
            PartitionOperation.TRUNCATE,
            MariaDBTruncatePartitionExpression,
            "ALTER TABLE `orders` TRUNCATE PARTITION `p0`",
        ),
        (
            PartitionOperation.EXCHANGE,
            MariaDBExchangePartitionStatement,
            "ALTER TABLE `orders` EXCHANGE PARTITION `p0` WITH TABLE `plain` WITH VALIDATION",
        ),
        (
            PartitionOperation.SPLIT,
            MariaDBReorganizePartitionExpression,
            "ALTER TABLE `orders` REORGANIZE PARTITION `p0` INTO "
            "(PARTITION `p0` VALUES LESS THAN (100), PARTITION `p1` VALUES LESS THAN (200))",
        ),
        (
            PartitionOperation.COALESCE,
            MariaDBCoalescePartitionExpression,
            "ALTER TABLE `orders` COALESCE PARTITION 2",
        ),
        (
            PartitionOperation.REMOVE_PARTITIONING,
            MariaDBRemovePartitioningExpression,
            "ALTER TABLE `orders` REMOVE PARTITIONING",
        ),
        (
            PartitionOperation.ANALYZE,
            MariaDBAnalyzePartitionExpression,
            "ALTER TABLE `orders` ANALYZE PARTITION `p0`",
        ),
        (
            PartitionOperation.CHECK,
            MariaDBCheckPartitionExpression,
            "ALTER TABLE `orders` CHECK PARTITION `p0`",
        ),
        (
            PartitionOperation.OPTIMIZE,
            MariaDBOptimizePartitionExpression,
            "ALTER TABLE `orders` OPTIMIZE PARTITION `p0`",
        ),
        (
            PartitionOperation.REBUILD,
            MariaDBRebuildPartitionExpression,
            "ALTER TABLE `orders` REBUILD PARTITION `p0`",
        ),
        (
            PartitionOperation.REPAIR,
            MariaDBRepairPartitionExpression,
            "ALTER TABLE `orders` REPAIR PARTITION `p0`",
        ),
    ],
)
def test_happy_paths_render_real_sql(dialect, operation, expression_class, expected):
    answer = _answer(dialect, operation)
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert type(answer.operations[0]) is expression_class
    assert _sql(answer) == expected


def test_derived_chains_render_real_sql(dialect):
    retention = _answer(dialect, PartitionOperation.RETENTION)
    assert _sql(retention) == (
        "ALTER TABLE `orders` DROP PARTITION `p0` | " "ALTER TABLE `orders` DROP PARTITION `p1`"
    )

    table_drop = _answer(dialect, PartitionOperation.TABLE_DROP)
    assert _sql(table_drop) == "DROP TABLE `orders`"

    sub_split = _answer(dialect, PartitionOperation.SUB_SPLIT)
    assert type(sub_split.operations[0]) is MariaDBReorganizePartitionExpression
    assert "REORGANIZE PARTITION" in _sql(sub_split)

    sub_merge = _answer(dialect, PartitionOperation.SUB_MERGE)
    assert "REORGANIZE PARTITION `p0`, `p1`" in _sql(sub_merge)


# -- refusals, absence and capability gates ----------------------------------


def test_exchange_validation_is_version_gated():
    """WITH VALIDATION parses from 11.4.13; below that the request is refused."""
    modern = MariaDBDialect(version=(11, 4, 13))
    valued = modern.suggest_partition_exchange(
        _request(modern, PartitionOperation.EXCHANGE)
    )
    assert valued.status is SuggestionAnswerStatus.SATISFIED
    assert valued.state is SuggestionValueState.VALUED

    older = MariaDBDialect(version=(10, 6, 28))
    refused = older.suggest_partition_exchange(
        _request(older, PartitionOperation.EXCHANGE)
    )
    assert refused.status is SuggestionAnswerStatus.REFUSED
    assert refused.state is SuggestionValueState.ABSENT
    assert refused.operations == ()
    assert refused.alternatives == (PartitionOperation.EXCHANGE,)
    assert any(
        report.name is PartitionProperty.VALIDATION and not report.honoured
        for report in refused.property_reports
    )


def test_no_names_is_a_satisfied_absent_answer(dialect):
    for operation in (
        PartitionOperation.DROP,
        PartitionOperation.TRUNCATE,
        PartitionOperation.ANALYZE,
        PartitionOperation.CHECK,
        PartitionOperation.OPTIMIZE,
        PartitionOperation.REBUILD,
        PartitionOperation.REPAIR,
    ):
        answer = _answer(dialect, operation, names=())
        assert answer.status is SuggestionAnswerStatus.SATISFIED
        assert answer.state is SuggestionValueState.ABSENT
        assert answer.operations == ()


def test_unspellable_operations_are_explicit_refusals(dialect):
    expected = {
        PartitionOperation.DETACH: PartitionOperation.EXCHANGE,
        PartitionOperation.ATTACH: PartitionOperation.EXCHANGE,
        PartitionOperation.MOVE: PartitionOperation.REBUILD,
    }
    for operation, alternative in expected.items():
        answer = _answer(dialect, operation)
        assert answer.status is SuggestionAnswerStatus.REFUSED
        assert answer.state is SuggestionValueState.ABSENT
        assert answer.alternatives == (alternative,)


@pytest.mark.parametrize(
    "operation,probe",
    [
        (PartitionOperation.ADD, "supports_add_partition"),
        (PartitionOperation.DROP, "supports_drop_partition"),
        (PartitionOperation.SPLIT, "supports_reorganize_partition"),
        (PartitionOperation.COALESCE, "supports_coalesce_partition"),
        (PartitionOperation.EXCHANGE, "supports_exchange_partition"),
        (PartitionOperation.ANALYZE, "supports_analyze_partition"),
        (PartitionOperation.SUB_SPLIT, "supports_subpartitioning"),
    ],
)
def test_capability_gates_their_operation(dialect, monkeypatch, operation, probe):
    monkeypatch.setattr(dialect, probe, lambda: False)
    answer = _answer(dialect, operation)
    assert answer.status is SuggestionAnswerStatus.REFUSED
    _assert_invariants(answer)


# -- create/drop table pair --------------------------------------------------


def test_create_and_drop_table_are_backend_owned(dialect):
    table = Table(dialect, "orders")
    create = dialect.suggest_create_table(CreateTableRequest(table=table))
    assert type(create) is CreateTableSuggestion
    assert create.status is SuggestionAnswerStatus.SATISFIED
    assert create.state is SuggestionValueState.ABSORBED
    assert create.inline is True
    assert create.transactional_ddl is dialect.supports_transactional_ddl()

    drop = dialect.suggest_drop_table(DropTableRequest(table=table))
    assert type(drop) is DropTableSuggestion
    assert drop.status is SuggestionAnswerStatus.SATISFIED
    assert drop.state is SuggestionValueState.VALUED
    assert drop.inline is True
    assert drop.statements[0].to_sql()[0] == "DROP TABLE `orders`"


def test_bare_table_names_are_refused(dialect):
    with pytest.raises(TypeError):
        CreateTableRequest(table="orders")
    with pytest.raises(TypeError):
        DropTableRequest(table="orders")
    with pytest.raises(TypeError):
        PartitionTableDropRequest(PartitionStrategy.RANGE, table="orders")
