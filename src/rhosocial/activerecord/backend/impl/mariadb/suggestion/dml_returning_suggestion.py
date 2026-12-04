# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/dml_returning_suggestion.py
"""MariaDB's DML-return suggestion.

MariaDB gained ``INSERT ... RETURNING`` in 10.5.0; before that an insert cannot
hand the new row back as a result set. A single-column, database-generated
integer primary key still lets the caller read ``LAST_INSERT_ID()``, and any
other key needs a follow-up read.

A follow-up read is operation-aware: INSERT and UPDATE read after the write,
by the key or the write predicate; DELETE must read before the write, because
the row no longer exists afterwards. That pre-read takes a row lock: without
one another transaction can replace the row between the read and the delete.

Every follow-up shares the write's transaction. A read outside it could miss
the version the write produced, so it is not a read-back at all.

The version gates are the dialect's own ``supports_returning_*``, because each
statement has its own threshold: DELETE accepts ``RETURNING`` from 10.2.0,
INSERT/REPLACE from 10.5.0, and UPDATE only from 13.0.0 (``RETURNING_UPDATE``).
Reading one statement's gate for another would answer "no RETURNING" for
servers that accept it. The request never carries a version.
"""

from typing import Optional

from ....suggestion import (
    BatchKeyLayout,
    DMLOperation,
    DMLReturningRequest,
    DMLReturningSuggestion,
    FollowUpKeySource,
    FollowUpLock,
    FollowUpTiming,
    ObjectKind,
    PrimaryKeyShape,
    ReturningColumns,
    ReturningConsistency,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    ReturningValueType,
    follow_up_read,
)
from ....suggestion.definitions import suggestion_property_reports

#: Every field of ``DMLReturningRequest``; an answer reports all six.
_REQUESTED = (
    "object_kind",
    "primary_key",
    "natural_key",
    "caller_key",
    "bulk",
    "operation",
)


def _reports():
    """One report per request field, all honoured by the selected answer."""
    return suggestion_property_reports(_REQUESTED, _REQUESTED)


#: Why a view is refused instead of assumed writable.
_NOT_WRITABLE_REASON = (
    "A view is not assumed writable; MariaDB cannot return a row with "
    "RETURNING from a view whose writability the point does not establish."
)
_NOT_WRITABLE_ALTERNATIVES = (
    "perform the write against the base table",
    "expose an updatable view with an INSTEAD OF trigger",
)
_NO_RETURN_REASON = (
    "The request carries no key the suggestion can read back by: no RETURNING "
    "gate is open, no single generated integer key qualifies for "
    "LAST_INSERT_ID(), and neither a natural nor a caller-supplied key was "
    "requested."
)
_NO_RETURN_ALTERNATIVES = (
    "declare a single integer database-generated primary key for LAST_INSERT_ID()",
    "read the row back by a natural or caller-supplied key",
    "enable INSERT ... RETURNING on MariaDB 10.5+",
)

_NOT_WRITABLE = DMLReturningSuggestion(
    writable=False,
    mechanism=ReturningMechanism.NONE,
    result=ReturningResult.NONE,
    columns=ReturningColumns.NONE,
    value_type=ReturningValueType.NONE,
    scope=ReturningScope.NONE,
    consistency=ReturningConsistency.NONE,
    alternatives=_NOT_WRITABLE_ALTERNATIVES,
    reason=_NOT_WRITABLE_REASON,
    property_reports=_reports(),
)

_NO_RETURN = DMLReturningSuggestion(
    writable=True,
    mechanism=ReturningMechanism.NONE,
    result=ReturningResult.NONE,
    columns=ReturningColumns.NONE,
    value_type=ReturningValueType.NONE,
    scope=ReturningScope.NONE,
    consistency=ReturningConsistency.NONE,
    alternatives=_NO_RETURN_ALTERNATIVES,
    reason=_NO_RETURN_REASON,
    property_reports=_reports(),
)


def _has_single_generated_integer_key(
    primary_key: Optional[PrimaryKeyShape],
) -> bool:
    """Whether ``LAST_INSERT_ID()`` can stand for the new row's key."""
    if primary_key is None:
        return False
    return len(primary_key.columns) == 1 and primary_key.integer and primary_key.database_generated


def _returning_plan(bulk: bool) -> DMLReturningSuggestion:
    return DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.RETURNING,
        result=ReturningResult.ROW,
        columns=ReturningColumns.ANY,
        value_type=ReturningValueType.ANY,
        scope=ReturningScope.PER_ROW if bulk else ReturningScope.SINGLE,
        consistency=ReturningConsistency.NONE,
        property_reports=_reports(),
    )


def _last_insert_id_plan(bulk: bool, step: Optional[int]) -> DMLReturningSuggestion:
    """The scalar plan, with a batch layout only when the step was read.

    ``LAST_INSERT_ID`` reports the batch's first key. The other keys follow
    only when consecutive values are ``step`` apart, and the step is session
    state rather than a constant, so an unread step leaves the layout ``NONE``
    instead of assuming 1.
    """
    if bulk and step is not None:
        batch_keys = BatchKeyLayout.FROM_FIRST
        batch_key_step = step
    else:
        batch_keys = BatchKeyLayout.NONE
        batch_key_step = 1
    return DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.LAST_INSERT_ID,
        result=ReturningResult.SCALAR,
        columns=ReturningColumns.PRIMARY_KEY_ONLY,
        value_type=ReturningValueType.INTEGER,
        scope=ReturningScope.FIRST_OF_BATCH if bulk else ReturningScope.SINGLE,
        consistency=ReturningConsistency.NONE,
        batch_keys=batch_keys,
        batch_key_step=batch_key_step,
        property_reports=_reports(),
    )


def _follow_up_plan(
    key_source: FollowUpKeySource, *, timing: FollowUpTiming
) -> DMLReturningSuggestion:
    lock = (
        FollowUpLock.ROW if timing is FollowUpTiming.BEFORE_WRITE else FollowUpLock.NONE
    )
    return DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.FOLLOW_UP,
        result=ReturningResult.ROW,
        columns=ReturningColumns.ANY,
        value_type=ReturningValueType.ANY,
        scope=ReturningScope.SINGLE,
        consistency=ReturningConsistency.SAME_TRANSACTION,
        follow_up=follow_up_read(
            key_source,
            timing=timing,
            consistency=ReturningConsistency.SAME_TRANSACTION,
            lock=lock,
        ),
        property_reports=_reports(),
    )


def _insert_follow_up_key(
    request: DMLReturningRequest,
) -> Optional[FollowUpKeySource]:
    if request.caller_key:
        return FollowUpKeySource.PRIMARY_KEY
    if request.natural_key:
        return FollowUpKeySource.NATURAL_KEY
    return None


class MariaDBDMLReturningSuggestionMixin:
    """Suggest MariaDB's DML-return plan for the configured version."""

    def suggest_dml_returning(self, request: DMLReturningRequest) -> DMLReturningSuggestion:
        if request.object_kind is ObjectKind.VIEW:
            return _NOT_WRITABLE

        if request.operation is DMLOperation.INSERT:
            if self.supports_returning_insert():
                return _returning_plan(request.bulk)
            if _has_single_generated_integer_key(request.primary_key):
                return _last_insert_id_plan(
                    request.bulk, self.session_auto_increment_step()
                )
            key_source = _insert_follow_up_key(request)
            if key_source is not None:
                return _follow_up_plan(key_source, timing=FollowUpTiming.AFTER_WRITE)
            return _NO_RETURN

        if request.operation is DMLOperation.UPDATE:
            if self.supports_returning_update():
                return _returning_plan(request.bulk)
            key_source = (
                FollowUpKeySource.PRIMARY_KEY
                if request.caller_key
                else FollowUpKeySource.WRITE_PREDICATE
            )
            return _follow_up_plan(key_source, timing=FollowUpTiming.AFTER_WRITE)

        if self.supports_returning_delete():
            return _returning_plan(request.bulk)
        key_source = (
            FollowUpKeySource.PRIMARY_KEY
            if request.caller_key
            else FollowUpKeySource.WRITE_PREDICATE
        )
        return _follow_up_plan(key_source, timing=FollowUpTiming.BEFORE_WRITE)
