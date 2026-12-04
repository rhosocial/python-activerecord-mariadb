# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_dml_returning_suggestion.py
"""MariaDB's DML-return suggestion, around the 10.5 and 13.0 RETURNING gates.

The suggestion answers how a write hands the affected row (or its generated
identity) back. MariaDB 10.5.0 added ``INSERT ... RETURNING`` and
``DELETE ... RETURNING``; ``UPDATE ... RETURNING`` waited until 13.0.0. Before
a gate only a single-column generated integer key of an INSERT has a scalar
answer, and anything else needs a follow-up read.

A follow-up read is operation-aware: INSERT and UPDATE read after the write,
DELETE must read before the write because the row is gone afterwards.
"""

from typing import Optional, Tuple

import pytest
from rhosocial.activerecord.backend.suggestion import (
    BatchKeyLayout,
    DMLOperation,
    DMLReturningRequest,
    DMLReturningSuggestion,
    DMLReturningSuggestionSupport,
    FollowUpKeySource,
    FollowUpTiming,
    ObjectKind,
    PrimaryKeyShape,
    ReturningColumns,
    ReturningConsistency,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    ReturningValueType,
)

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

_IMPLEMENTATION_MODULE = (
    "rhosocial.activerecord.backend.impl.mariadb.suggestion.dml_returning_suggestion"
)

pytestmark = [pytest.mark.feature]

BEFORE_RETURNING = (10, 4, 34)
AT_RETURNING = (10, 5, 29)
# An LTS release between the INSERT gate (10.5) and the UPDATE gate (13.0):
# INSERT/DELETE RETURNING is accepted here while UPDATE RETURNING is not.
BETWEEN_GATES = (12, 3, 3)
AT_UPDATE_RETURNING = (13, 0, 0)


def _pk(
    columns: Tuple[str, ...] = ("id",),
    integer: bool = True,
    generated: bool = True,
) -> PrimaryKeyShape:
    return PrimaryKeyShape(columns=columns, integer=integer, database_generated=generated)


def _request(
    object_kind: ObjectKind = ObjectKind.TABLE,
    primary_key: Optional[PrimaryKeyShape] = None,
    natural_key: bool = False,
    caller_key: bool = False,
    bulk: bool = False,
    operation: DMLOperation = DMLOperation.INSERT,
) -> DMLReturningRequest:
    return DMLReturningRequest(
        object_kind=object_kind,
        primary_key=primary_key,
        natural_key=natural_key,
        caller_key=caller_key,
        bulk=bulk,
        operation=operation,
    )


def _assert_returning(suggestion: DMLReturningSuggestion, bulk: bool) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.RETURNING
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.value_type is ReturningValueType.ANY
    assert suggestion.scope is (ReturningScope.PER_ROW if bulk else ReturningScope.SINGLE)
    assert suggestion.consistency is ReturningConsistency.NONE
    assert suggestion.follow_up is None


def _assert_last_insert_id(suggestion: DMLReturningSuggestion, bulk: bool) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.LAST_INSERT_ID
    assert suggestion.result is ReturningResult.SCALAR
    assert suggestion.columns is ReturningColumns.PRIMARY_KEY_ONLY
    assert suggestion.value_type is ReturningValueType.INTEGER
    assert suggestion.scope is (ReturningScope.FIRST_OF_BATCH if bulk else ReturningScope.SINGLE)
    assert suggestion.consistency is ReturningConsistency.NONE
    assert suggestion.follow_up is None
    assert suggestion.batch_keys is (
        BatchKeyLayout.FROM_FIRST if bulk else BatchKeyLayout.NONE
    )


def _assert_follow_up(
    suggestion: DMLReturningSuggestion,
    key_source: FollowUpKeySource,
    timing: FollowUpTiming,
) -> None:
    consistency = (
        ReturningConsistency.SAME_TRANSACTION
        if timing is FollowUpTiming.BEFORE_WRITE
        else ReturningConsistency.SAME_SESSION
    )
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.value_type is ReturningValueType.ANY
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.consistency is consistency

    plan = suggestion.follow_up
    assert plan is not None
    assert plan.timing is timing
    assert plan.key_source is key_source
    assert plan.columns is ReturningColumns.ANY
    assert plan.scope is ReturningScope.SINGLE
    assert plan.consistency is consistency


def _assert_no_return(suggestion: DMLReturningSuggestion) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.result is ReturningResult.NONE
    assert suggestion.columns is ReturningColumns.NONE
    assert suggestion.value_type is ReturningValueType.NONE
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.consistency is ReturningConsistency.NONE
    assert suggestion.follow_up is None


def test_the_dialect_implements_the_protocol():
    assert isinstance(MariaDBDialect(version=AT_RETURNING), DMLReturningSuggestionSupport)


def test_the_answer_comes_from_the_backend_suggestion_package():
    dialect = MariaDBDialect(version=AT_RETURNING)

    assert dialect.suggest_dml_returning.__module__ == _IMPLEMENTATION_MODULE
    assert type(dialect).suggest_dml_returning.__module__ == _IMPLEMENTATION_MODULE


@pytest.mark.parametrize("version", [BEFORE_RETURNING, AT_RETURNING, BETWEEN_GATES])
def test_a_view_is_not_writable_in_any_version(version):
    suggestion = MariaDBDialect(version=version).suggest_dml_returning(
        _request(object_kind=ObjectKind.VIEW, primary_key=_pk())
    )

    assert not suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.result is ReturningResult.NONE
    assert suggestion.columns is ReturningColumns.NONE
    assert suggestion.value_type is ReturningValueType.NONE
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.consistency is ReturningConsistency.NONE
    assert suggestion.follow_up is None


@pytest.mark.parametrize("bulk", [False, True])
def test_at_or_after_10_5_an_insert_uses_returning(bulk):
    dialect = MariaDBDialect(version=AT_RETURNING)
    suggestion = dialect.suggest_dml_returning(_request(primary_key=_pk(), bulk=bulk))

    _assert_returning(suggestion, bulk)


@pytest.mark.parametrize("bulk", [False, True])
def test_between_the_gates_the_insert_switch_not_the_update_switch_decides(bulk):
    dialect = MariaDBDialect(version=BETWEEN_GATES)

    # 12.3 accepts INSERT RETURNING but not UPDATE RETURNING. A suggestion that
    # read the UPDATE gate (13.0) would wrongly fall through to LAST_INSERT_ID.
    assert dialect.supports_returning_insert()
    assert not dialect.supports_returning_update()

    _assert_returning(
        dialect.suggest_dml_returning(
            _request(primary_key=_pk(), bulk=bulk, operation=DMLOperation.INSERT)
        ),
        bulk,
    )


@pytest.mark.parametrize("bulk", [False, True])
def test_before_10_5_a_generated_integer_key_uses_last_insert_id(bulk):
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(
            primary_key=_pk(integer=True, generated=True),
            bulk=bulk,
            operation=DMLOperation.INSERT,
        )
    )

    _assert_last_insert_id(suggestion, bulk)


@pytest.mark.parametrize("bulk", [False, True])
def test_before_10_5_a_string_key_reads_back_by_its_natural_key(bulk):
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(
            primary_key=_pk(columns=("code",), integer=False, generated=False),
            natural_key=True,
            bulk=bulk,
            operation=DMLOperation.INSERT,
        )
    )

    # A follow-up is a single-row read; it does not scale to a batch, so the
    # scope stays SINGLE even when the insert is bulk.
    _assert_follow_up(
        suggestion,
        FollowUpKeySource.NATURAL_KEY,
        FollowUpTiming.AFTER_WRITE,
    )


def test_before_10_5_a_caller_supplied_integer_key_reads_back_by_its_key():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(
            primary_key=_pk(integer=True, generated=False),
            caller_key=True,
            operation=DMLOperation.INSERT,
        )
    )

    _assert_follow_up(
        suggestion,
        FollowUpKeySource.PRIMARY_KEY,
        FollowUpTiming.AFTER_WRITE,
    )


def test_before_10_5_a_composite_key_reads_back_by_its_key():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(
            primary_key=_pk(columns=("tenant", "code"), integer=False),
            caller_key=True,
            operation=DMLOperation.INSERT,
        )
    )

    _assert_follow_up(
        suggestion,
        FollowUpKeySource.PRIMARY_KEY,
        FollowUpTiming.AFTER_WRITE,
    )


def test_before_10_5_a_keyless_table_is_writable_without_a_return():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=None, operation=DMLOperation.INSERT)
    )

    _assert_no_return(suggestion)


@pytest.mark.parametrize("bulk", [False, True])
def test_at_or_after_13_0_an_update_uses_returning(bulk):
    dialect = MariaDBDialect(version=AT_UPDATE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), bulk=bulk, operation=DMLOperation.UPDATE)
    )

    _assert_returning(suggestion, bulk)


@pytest.mark.parametrize("version", [BEFORE_RETURNING, AT_RETURNING, BETWEEN_GATES])
def test_before_13_0_an_update_reads_back_after_the_write(version):
    dialect = MariaDBDialect(version=version)
    assert not dialect.supports_returning_update()

    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), operation=DMLOperation.UPDATE)
    )

    _assert_follow_up(
        suggestion,
        FollowUpKeySource.WRITE_PREDICATE,
        FollowUpTiming.AFTER_WRITE,
    )


def test_before_13_0_an_update_by_a_caller_key_reads_back_by_its_key():
    dialect = MariaDBDialect(version=BETWEEN_GATES)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), caller_key=True, operation=DMLOperation.UPDATE)
    )

    _assert_follow_up(
        suggestion,
        FollowUpKeySource.PRIMARY_KEY,
        FollowUpTiming.AFTER_WRITE,
    )


@pytest.mark.parametrize("bulk", [False, True])
def test_at_or_after_10_5_a_delete_uses_returning(bulk):
    dialect = MariaDBDialect(version=AT_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), bulk=bulk, operation=DMLOperation.DELETE)
    )

    _assert_returning(suggestion, bulk)


def test_before_10_5_a_delete_reads_before_the_write():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), operation=DMLOperation.DELETE)
    )

    _assert_follow_up(
        suggestion,
        FollowUpKeySource.WRITE_PREDICATE,
        FollowUpTiming.BEFORE_WRITE,
    )


def test_before_10_5_a_delete_by_a_caller_key_reads_before_the_write():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), caller_key=True, operation=DMLOperation.DELETE)
    )

    _assert_follow_up(
        suggestion,
        FollowUpKeySource.PRIMARY_KEY,
        FollowUpTiming.BEFORE_WRITE,
    )


_REQUEST_PROPERTIES = (
    "object_kind",
    "primary_key",
    "natural_key",
    "caller_key",
    "bulk",
    "operation",
)


def _assert_request_reports(suggestion: DMLReturningSuggestion) -> None:
    """Every answer reports all six request fields, never a silent subset."""
    assert [report.name for report in suggestion.property_reports] == list(_REQUEST_PROPERTIES)
    assert all(report.honoured for report in suggestion.property_reports)


def test_every_answer_covers_all_six_request_properties():
    returning = MariaDBDialect(version=AT_RETURNING).suggest_dml_returning(
        _request(primary_key=_pk())
    )
    last_insert_id = MariaDBDialect(version=BEFORE_RETURNING).suggest_dml_returning(
        _request(primary_key=_pk())
    )
    follow_up = MariaDBDialect(version=BEFORE_RETURNING).suggest_dml_returning(
        _request(primary_key=_pk(integer=False, generated=False), caller_key=True)
    )
    no_return = MariaDBDialect(version=BEFORE_RETURNING).suggest_dml_returning(
        _request(primary_key=None)
    )
    view = MariaDBDialect(version=AT_RETURNING).suggest_dml_returning(
        _request(object_kind=ObjectKind.VIEW, primary_key=_pk())
    )

    for suggestion in (returning, last_insert_id, follow_up, no_return, view):
        _assert_request_reports(suggestion)


def test_state_separates_a_named_mechanism_from_an_absent_one():
    valued = MariaDBDialect(version=AT_RETURNING).suggest_dml_returning(_request(primary_key=_pk()))
    absent = MariaDBDialect(version=BEFORE_RETURNING).suggest_dml_returning(
        _request(primary_key=None)
    )

    assert valued.state == "valued"
    assert absent.state == "absent"


def test_a_keyless_no_return_names_its_reason_and_alternatives():
    suggestion = MariaDBDialect(version=BEFORE_RETURNING).suggest_dml_returning(
        _request(primary_key=None)
    )

    _assert_no_return(suggestion)
    assert suggestion.reason
    assert "LAST_INSERT_ID" in suggestion.reason
    assert suggestion.alternatives
    assert any("LAST_INSERT_ID" in alternative for alternative in suggestion.alternatives)


def test_a_view_refusal_names_its_reason_and_alternatives():
    suggestion = MariaDBDialect(version=AT_RETURNING).suggest_dml_returning(
        _request(object_kind=ObjectKind.VIEW, primary_key=_pk())
    )

    assert not suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.state == "absent"
    assert suggestion.reason
    assert "view" in suggestion.reason.lower()
    assert suggestion.alternatives
