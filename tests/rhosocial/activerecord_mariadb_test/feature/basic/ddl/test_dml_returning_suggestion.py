# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_dml_returning_suggestion.py
"""MariaDB's DML-return suggestion, around the per-statement RETURNING gates.

The suggestion answers how a write hands the affected row (or its generated
identity) back. Each statement has its own threshold: ``DELETE ... RETURNING``
was measured accepted from 10.2, ``INSERT ... RETURNING`` from 10.5, and
``UPDATE ... RETURNING`` only from 13.0. Before a gate only a single-column
generated integer key of an INSERT has a scalar answer, and anything else needs
a follow-up read.

A follow-up read is operation-aware: INSERT and UPDATE read after the write,
DELETE must read before the write because the row is gone afterwards. The
DELETE pre-read takes a row lock so another transaction cannot replace the row
between the read and the delete; every follow-up shares the write's
transaction, because a weaker read cannot promise the row that was written.
"""

from typing import Optional, Tuple

import pytest
from rhosocial.activerecord.backend.suggestion import (
    BatchKeyLayout,
    DMLOperation,
    DMLReturningFallback,
    DMLReturningRequest,
    DMLReturningSuggestion,
    DMLReturningSuggestionSupport,
    FollowUpKeySource,
    FollowUpLock,
    FollowUpTiming,
    ObjectKind,
    PrimaryKeyShape,
    ReturningColumns,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
)

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

_IMPLEMENTATION_MODULE = (
    "rhosocial.activerecord.backend.impl.mariadb.suggestion.dml_returning_suggestion"
)

pytestmark = [pytest.mark.feature]

# One version on each side of a statement's own gate: DELETE 10.2,
# INSERT 10.5, UPDATE 13.0.
BEFORE_DELETE_RETURNING = (10, 1, 48)
AT_DELETE_RETURNING = (10, 2, 44)
BEFORE_INSERT_RETURNING = (10, 4, 34)
AT_INSERT_RETURNING = (10, 5, 29)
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
    assert suggestion.mechanism is ReturningMechanism.IMMEDIATE
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.scope is (ReturningScope.PER_ROW if bulk else ReturningScope.SINGLE)
    assert suggestion.follow_up is None


def _assert_last_insert_id(
    suggestion: DMLReturningSuggestion,
    bulk: bool,
    *,
    batch_keys: BatchKeyLayout = BatchKeyLayout.NONE,
    batch_key_step: int = 1,
) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.IMMEDIATE
    assert suggestion.result is ReturningResult.SCALAR
    assert suggestion.columns is ReturningColumns.KEY_ONLY
    assert suggestion.scope is (ReturningScope.BATCH_SCALAR if bulk else ReturningScope.SINGLE)
    assert suggestion.follow_up is None
    assert suggestion.batch_keys is batch_keys
    assert suggestion.batch_key_step == batch_key_step


def _assert_follow_up(
    suggestion: DMLReturningSuggestion,
    key_source: FollowUpKeySource,
    timing: FollowUpTiming,
) -> None:
    lock = FollowUpLock.ROW if timing is FollowUpTiming.BEFORE_WRITE else FollowUpLock.NONE
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.scope is ReturningScope.SINGLE

    plan = suggestion.follow_up
    assert plan is not None
    assert plan.timing is timing
    assert plan.key_source is key_source
    assert plan.lock is lock


def _assert_no_return(suggestion: DMLReturningSuggestion) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.result is ReturningResult.NONE
    assert suggestion.columns is ReturningColumns.NONE
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.follow_up is None


def test_the_dialect_implements_the_protocol():
    dialect = MariaDBDialect(version=AT_INSERT_RETURNING)

    assert isinstance(dialect, DMLReturningSuggestionSupport)


def test_the_answer_comes_from_the_backend_suggestion_package():
    dialect = MariaDBDialect(version=AT_INSERT_RETURNING)

    assert dialect.suggest_dml_returning.__module__ == _IMPLEMENTATION_MODULE
    assert type(dialect).suggest_dml_returning.__module__ == _IMPLEMENTATION_MODULE


@pytest.mark.parametrize(
    "version",
    [BEFORE_DELETE_RETURNING, BEFORE_INSERT_RETURNING, AT_INSERT_RETURNING, BETWEEN_GATES],
)
def test_a_view_is_not_writable_in_any_version(version):
    suggestion = MariaDBDialect(version=version).suggest_dml_returning(
        _request(object_kind=ObjectKind.VIEW, primary_key=_pk())
    )

    assert not suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.result is ReturningResult.NONE
    assert suggestion.columns is ReturningColumns.NONE
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.follow_up is None


@pytest.mark.parametrize("bulk", [False, True])
def test_at_or_after_10_5_an_insert_uses_returning(bulk):
    dialect = MariaDBDialect(version=AT_INSERT_RETURNING)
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
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(
            primary_key=_pk(integer=True, generated=True),
            bulk=bulk,
            operation=DMLOperation.INSERT,
        )
    )

    # No session step was recorded on this dialect, so a batch declares no
    # derivable key layout even though LAST_INSERT_ID reports the first key.
    _assert_last_insert_id(suggestion, bulk)


def test_a_bulk_last_insert_id_uses_the_recorded_session_step():
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
    dialect.set_server_parameters({"auto_increment_increment": "3"})

    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), bulk=True, operation=DMLOperation.INSERT)
    )

    _assert_last_insert_id(
        suggestion,
        bulk=True,
        batch_keys=BatchKeyLayout.FROM_FIRST,
        batch_key_step=3,
    )


@pytest.mark.parametrize("recorded", ["0", "-1", "not-a-number", ""])
def test_an_unusable_recorded_step_leaves_no_batch_layout(recorded):
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
    dialect.set_server_parameters({"auto_increment_increment": recorded})

    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), bulk=True, operation=DMLOperation.INSERT)
    )

    _assert_last_insert_id(suggestion, bulk=True)


def test_a_single_insert_states_no_batch_layout_even_with_a_session_step():
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
    dialect.set_server_parameters({"auto_increment_increment": "3"})

    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), bulk=False, operation=DMLOperation.INSERT)
    )

    _assert_last_insert_id(suggestion, bulk=False)


@pytest.mark.parametrize("bulk", [False, True])
def test_before_10_5_a_string_key_reads_back_by_its_natural_key(bulk):
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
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
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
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
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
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
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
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


@pytest.mark.parametrize("version", [BEFORE_INSERT_RETURNING, AT_INSERT_RETURNING, BETWEEN_GATES])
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


@pytest.mark.parametrize(
    "version,insert,delete",
    [
        (BEFORE_DELETE_RETURNING, False, False),
        (AT_DELETE_RETURNING, False, True),
        (BEFORE_INSERT_RETURNING, False, True),
        (AT_INSERT_RETURNING, True, True),
        (AT_UPDATE_RETURNING, True, True),
    ],
)
def test_insert_and_delete_do_not_share_a_version_gate(version, insert, delete):
    dialect = MariaDBDialect(version=version)

    # DELETE RETURNING arrived in 10.2, INSERT only in 10.5. One shared key
    # would either refuse DELETE on 10.2-10.4 or admit INSERT there.
    assert dialect.supports_returning_insert() is insert
    assert dialect.supports_returning_delete() is delete
    assert dialect.supports_returning_for_delete() is delete


@pytest.mark.parametrize(
    "version",
    [AT_DELETE_RETURNING, BEFORE_INSERT_RETURNING, AT_INSERT_RETURNING, BETWEEN_GATES],
)
@pytest.mark.parametrize("bulk", [False, True])
def test_at_or_after_10_2_a_delete_uses_returning(version, bulk):
    dialect = MariaDBDialect(version=version)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), bulk=bulk, operation=DMLOperation.DELETE)
    )

    _assert_returning(suggestion, bulk)


def test_before_10_2_a_delete_reads_before_the_write_with_a_row_lock():
    dialect = MariaDBDialect(version=BEFORE_DELETE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), operation=DMLOperation.DELETE)
    )

    _assert_follow_up(
        suggestion,
        FollowUpKeySource.WRITE_PREDICATE,
        FollowUpTiming.BEFORE_WRITE,
    )


def test_before_10_2_a_delete_by_a_caller_key_reads_before_the_write_with_a_row_lock():
    dialect = MariaDBDialect(version=BEFORE_DELETE_RETURNING)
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
    returning = MariaDBDialect(version=AT_INSERT_RETURNING).suggest_dml_returning(
        _request(primary_key=_pk())
    )
    last_insert_id = MariaDBDialect(version=BEFORE_INSERT_RETURNING).suggest_dml_returning(
        _request(primary_key=_pk())
    )
    follow_up = MariaDBDialect(version=BEFORE_INSERT_RETURNING).suggest_dml_returning(
        _request(primary_key=_pk(integer=False, generated=False), caller_key=True)
    )
    no_return = MariaDBDialect(version=BEFORE_INSERT_RETURNING).suggest_dml_returning(
        _request(primary_key=None)
    )
    view = MariaDBDialect(version=AT_INSERT_RETURNING).suggest_dml_returning(
        _request(object_kind=ObjectKind.VIEW, primary_key=_pk())
    )

    for suggestion in (returning, last_insert_id, follow_up, no_return, view):
        _assert_request_reports(suggestion)


def test_state_separates_a_named_mechanism_from_an_absent_one():
    valued = MariaDBDialect(version=AT_INSERT_RETURNING).suggest_dml_returning(
        _request(primary_key=_pk())
    )
    absent = MariaDBDialect(version=BEFORE_INSERT_RETURNING).suggest_dml_returning(
        _request(primary_key=None)
    )

    assert valued.state == "valued"
    assert absent.state == "absent"


def test_a_keyless_no_return_names_its_reason_and_alternatives():
    suggestion = MariaDBDialect(version=BEFORE_INSERT_RETURNING).suggest_dml_returning(
        _request(primary_key=None)
    )

    _assert_no_return(suggestion)
    assert suggestion.reason
    assert "LAST_INSERT_ID" in suggestion.reason
    # A refusal names the mechanism kind, and the prose survives in the reason.
    assert suggestion.alternatives == (
        DMLReturningFallback.SUPPLY_KEY,
        DMLReturningFallback.FOLLOW_UP_READ,
        DMLReturningFallback.NEWER_VERSION,
    )
    assert "Declare a single integer database-generated primary key" in suggestion.reason
    assert "read the row back by a natural or caller-supplied key" in suggestion.reason
    assert "enable INSERT ... RETURNING on MariaDB 10.5+" in suggestion.reason


def test_a_view_refusal_names_its_reason_and_alternatives():
    suggestion = MariaDBDialect(version=AT_INSERT_RETURNING).suggest_dml_returning(
        _request(object_kind=ObjectKind.VIEW, primary_key=_pk())
    )

    assert not suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.state == "absent"
    assert suggestion.reason
    assert "view" in suggestion.reason.lower()
    # Writing through the view's base table is the one route the object allows.
    assert suggestion.alternatives == (DMLReturningFallback.WRITABLE_OBJECT,) * 2
    assert "Perform the write against the base table" in suggestion.reason
    assert "updatable view with an INSTEAD OF trigger" in suggestion.reason


def test_a_refusal_only_names_enumerated_fallbacks():
    """Every DML-return refusal stays inside the closed fallback vocabulary."""
    dialect = MariaDBDialect(version=BEFORE_INSERT_RETURNING)
    for request in (
        # No key at all: no mechanism can hand the row back.
        _request(primary_key=None),
        _request(primary_key=None, natural_key=False, caller_key=False, bulk=True),
        # A view is not assumed writable, in any version.
        _request(object_kind=ObjectKind.VIEW, primary_key=None),
        _request(object_kind=ObjectKind.VIEW, primary_key=_pk()),
    ):
        suggestion = dialect.suggest_dml_returning(request)
        assert suggestion.state == "absent", request.object_kind
        assert suggestion.alternatives
        assert all(
            isinstance(alternative, DMLReturningFallback) for alternative in suggestion.alternatives
        )
