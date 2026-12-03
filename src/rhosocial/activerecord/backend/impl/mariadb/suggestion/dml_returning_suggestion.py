# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/dml_returning_suggestion.py
"""MariaDB's insert-return suggestion.

MariaDB gained ``INSERT ... RETURNING`` in 10.5.0; before that an insert cannot
hand the new row back as a result set. A single-column, database-generated
integer primary key still lets the caller read ``LAST_INSERT_ID()``, and any
other key needs a follow-up read inside the same transaction.

The version gate is ``supports_returning_insert`` -- INSERT only. UPDATE grew
its own ``RETURNING`` as late as 13.0.0 (``RETURNING_UPDATE``), so reading that
gate here would answer "no RETURNING" for every 10.5-12.x server that accepts
INSERT RETURNING. The request never carries a version.
"""

from typing import Optional

from ....suggestion import (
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

_NOT_WRITABLE = DMLReturningSuggestion(
    writable=False,
    mechanism=ReturningMechanism.NONE,
    result=ReturningResult.NONE,
    columns=ReturningColumns.NONE,
    value_type=ReturningValueType.NONE,
    scope=ReturningScope.NONE,
    consistency=ReturningConsistency.NONE,
)

_NO_RETURN = DMLReturningSuggestion(
    writable=True,
    mechanism=ReturningMechanism.NONE,
    result=ReturningResult.NONE,
    columns=ReturningColumns.NONE,
    value_type=ReturningValueType.NONE,
    scope=ReturningScope.NONE,
    consistency=ReturningConsistency.NONE,
)

_FOLLOW_UP = DMLReturningSuggestion(
    writable=True,
    mechanism=ReturningMechanism.FOLLOW_UP,
    result=ReturningResult.ROW,
    columns=ReturningColumns.ANY,
    value_type=ReturningValueType.ANY,
    scope=ReturningScope.SINGLE,
    consistency=ReturningConsistency.SAME_TRANSACTION,
)


def _has_single_generated_integer_key(
    primary_key: Optional[PrimaryKeyShape],
) -> bool:
    """Whether ``LAST_INSERT_ID()`` can stand for the new row's key."""
    if primary_key is None:
        return False
    return (
        len(primary_key.columns) == 1
        and primary_key.integer
        and primary_key.database_generated
    )


def _returning_plan(bulk: bool) -> DMLReturningSuggestion:
    return DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.RETURNING,
        result=ReturningResult.ROW,
        columns=ReturningColumns.ANY,
        value_type=ReturningValueType.ANY,
        scope=ReturningScope.PER_ROW if bulk else ReturningScope.SINGLE,
        consistency=ReturningConsistency.NONE,
    )


def _last_insert_id_plan(bulk: bool) -> DMLReturningSuggestion:
    return DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.LAST_INSERT_ID,
        result=ReturningResult.SCALAR,
        columns=ReturningColumns.PRIMARY_KEY_ONLY,
        value_type=ReturningValueType.INTEGER,
        scope=ReturningScope.FIRST_OF_BATCH if bulk else ReturningScope.SINGLE,
        consistency=ReturningConsistency.NONE,
    )


class MariaDBDMLReturningSuggestionMixin(DMLReturningSuggestionSupport):
    """Suggest MariaDB's insert-return plan for the configured version."""

    def suggest_dml_returning(
        self, request: DMLReturningRequest
    ) -> DMLReturningSuggestion:
        if request.object_kind is ObjectKind.VIEW:
            return _NOT_WRITABLE

        if self.supports_returning_insert():
            return _returning_plan(request.bulk)

        if _has_single_generated_integer_key(request.primary_key):
            return _last_insert_id_plan(request.bulk)

        if request.natural_key or request.caller_key:
            return _FOLLOW_UP

        return _NO_RETURN
