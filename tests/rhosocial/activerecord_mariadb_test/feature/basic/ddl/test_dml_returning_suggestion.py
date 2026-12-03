# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_dml_returning_suggestion.py
"""MariaDB's insert-return suggestion, around the 10.5 RETURNING boundary.

The suggestion answers how an INSERT hands the new row (or its generated
identity) back. MariaDB 10.5.0 added ``INSERT ... RETURNING``; before that only
a single-column generated integer key has a scalar answer, and anything else
needs a follow-up read keyed by a natural or caller-supplied key.
"""

from typing import Optional, Tuple

import pytest

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.suggestion import (
    DMLReturningRequest,
    DMLReturningSuggestion,
    DMLReturningSuggestionSupport,
    ObjectKind,
    PrimaryKeyShape,
    ReturningColumns,
    ReturningConsistency,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    ReturningValueType,
)

_IMPLEMENTATION_MODULE = (
    "rhosocial.activerecord.backend.impl.mariadb.suggestion.dml_returning_suggestion"
)

pytestmark = [pytest.mark.feature]

BEFORE_RETURNING = (10, 4, 34)
AT_RETURNING = (10, 5, 29)
# An LTS release between the INSERT gate (10.5) and the UPDATE gate (13.0):
# INSERT RETURNING is accepted here while UPDATE RETURNING is not.
BETWEEN_GATES = (12, 3, 3)


def _pk(
    columns: Tuple[str, ...] = ("id",),
    integer: bool = True,
    generated: bool = True,
) -> PrimaryKeyShape:
    return PrimaryKeyShape(
        columns=columns, integer=integer, database_generated=generated
    )


def _request(
    object_kind: ObjectKind = ObjectKind.TABLE,
    primary_key: Optional[PrimaryKeyShape] = None,
    natural_key: bool = False,
    caller_key: bool = False,
    bulk: bool = False,
) -> DMLReturningRequest:
    return DMLReturningRequest(
        object_kind=object_kind,
        primary_key=primary_key,
        natural_key=natural_key,
        caller_key=caller_key,
        bulk=bulk,
    )


def _assert_returning(suggestion: DMLReturningSuggestion, bulk: bool) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.RETURNING
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.value_type is ReturningValueType.ANY
    assert suggestion.scope is (
        ReturningScope.PER_ROW if bulk else ReturningScope.SINGLE
    )
    assert suggestion.consistency is ReturningConsistency.NONE


def _assert_last_insert_id(suggestion: DMLReturningSuggestion, bulk: bool) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.LAST_INSERT_ID
    assert suggestion.result is ReturningResult.SCALAR
    assert suggestion.columns is ReturningColumns.PRIMARY_KEY_ONLY
    assert suggestion.value_type is ReturningValueType.INTEGER
    assert suggestion.scope is (
        ReturningScope.FIRST_OF_BATCH if bulk else ReturningScope.SINGLE
    )
    assert suggestion.consistency is ReturningConsistency.NONE


def _assert_follow_up(suggestion: DMLReturningSuggestion) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.value_type is ReturningValueType.ANY
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.consistency is ReturningConsistency.SAME_TRANSACTION


def _assert_no_return(suggestion: DMLReturningSuggestion) -> None:
    assert suggestion.writable
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.result is ReturningResult.NONE
    assert suggestion.columns is ReturningColumns.NONE
    assert suggestion.value_type is ReturningValueType.NONE
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.consistency is ReturningConsistency.NONE


def test_the_dialect_implements_the_protocol():
    assert isinstance(
        MariaDBDialect(version=AT_RETURNING), DMLReturningSuggestionSupport
    )


def test_the_answer_comes_from_the_backend_suggestion_package():
    dialect = MariaDBDialect(version=AT_RETURNING)

    assert dialect.suggest_dml_returning.__module__ == _IMPLEMENTATION_MODULE
    assert (
        type(dialect).suggest_dml_returning.__module__ == _IMPLEMENTATION_MODULE
    )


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


@pytest.mark.parametrize("bulk", [False, True])
def test_at_or_after_10_5_an_insert_uses_returning(bulk):
    dialect = MariaDBDialect(version=AT_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(), bulk=bulk)
    )

    _assert_returning(suggestion, bulk)


@pytest.mark.parametrize("bulk", [False, True])
def test_between_the_gates_the_insert_switch_not_the_update_switch_decides(bulk):
    dialect = MariaDBDialect(version=BETWEEN_GATES)

    # 12.3 accepts INSERT RETURNING but not UPDATE RETURNING. A suggestion that
    # read the UPDATE gate (13.0) would wrongly fall through to LAST_INSERT_ID.
    assert dialect.supports_returning_insert()
    assert not dialect.supports_returning_update()

    _assert_returning(
        dialect.suggest_dml_returning(_request(primary_key=_pk(), bulk=bulk)),
        bulk,
    )


@pytest.mark.parametrize("bulk", [False, True])
def test_before_10_5_a_generated_integer_key_uses_last_insert_id(bulk):
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(integer=True, generated=True), bulk=bulk)
    )

    _assert_last_insert_id(suggestion, bulk)


@pytest.mark.parametrize("bulk", [False, True])
def test_before_10_5_a_string_key_needs_a_follow_up_read(bulk):
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(
            primary_key=_pk(columns=("code",), integer=False, generated=False),
            natural_key=True,
            bulk=bulk,
        )
    )

    # A follow-up is a single-row read; it does not scale to a batch, so the
    # scope stays SINGLE even when the insert is bulk.
    _assert_follow_up(suggestion)


def test_before_10_5_a_caller_supplied_integer_key_needs_a_follow_up_read():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(primary_key=_pk(integer=True, generated=False), caller_key=True)
    )

    _assert_follow_up(suggestion)


def test_before_10_5_a_composite_key_needs_a_follow_up_read():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(
        _request(
            primary_key=_pk(columns=("tenant", "code"), integer=False),
            caller_key=True,
        )
    )

    _assert_follow_up(suggestion)


def test_before_10_5_a_keyless_table_is_writable_without_a_return():
    dialect = MariaDBDialect(version=BEFORE_RETURNING)
    suggestion = dialect.suggest_dml_returning(_request(primary_key=None))

    _assert_no_return(suggestion)
