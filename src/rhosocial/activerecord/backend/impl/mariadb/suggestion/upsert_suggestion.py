# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/upsert_suggestion.py
"""MariaDB's upsert answer.

``ON DUPLICATE KEY UPDATE`` fires on any unique violation, so the clause cannot
name the uniqueness that triggers it: every accepted request is
``DUPLICATE_KEY_CLAUSE`` with ``IMPLICIT`` target mode.
The dialect therefore refuses three intents it cannot honour:

- a named ``target`` -- the clause cannot name a uniqueness, so the caller's
  intent (this conflict, not any conflict) would be silently widened;
- ``DO_NOTHING`` -- ``INSERT IGNORE`` is not a conflict-only no-op: it also
  downgrades unrelated errors (data truncation, a bad foreign key) to warnings;
- a guarded update -- the update branch has no ``WHERE``, so the predicate
  would be dropped.

Every refusal is a value, never an exception: the model layer raises from it.
"""

from ....suggestion import (
    ConflictAction,
    ObjectKind,
    SuggestionAnswerStatus,
    UpsertFallback,
    UpsertMechanism,
    UpsertRequest,
    UpsertSuggestion,
    UpsertTargetMode,
)

_NOT_WRITABLE = UpsertSuggestion(
    status=SuggestionAnswerStatus.REFUSED,
    alternatives=(UpsertFallback.WRITABLE_OBJECT,),
    reason="a view is not assumed writable",
)

_NAMED_TARGET_REFUSED = UpsertSuggestion(
    status=SuggestionAnswerStatus.REFUSED,
    reason=(
        "ON DUPLICATE KEY UPDATE fires on any unique violation and cannot name "
        "the uniqueness that should trigger it"
    ),
)

_CONSTRAINT_TARGET_REFUSED = UpsertSuggestion(
    status=SuggestionAnswerStatus.REFUSED,
    reason=(
        "ON DUPLICATE KEY UPDATE has no ON CONSTRAINT form and cannot name a "
        "unique constraint"
    ),
)

_DO_NOTHING_REFUSED = UpsertSuggestion(
    status=SuggestionAnswerStatus.REFUSED,
    reason=(
        "MariaDB has no DO NOTHING conflict clause; INSERT IGNORE also downgrades "
        "unrelated errors to warnings"
    ),
)

_GUARDED_UPDATE_REFUSED = UpsertSuggestion(
    status=SuggestionAnswerStatus.REFUSED,
    reason="ON DUPLICATE KEY UPDATE has no WHERE on the update branch",
)

_ACCEPTED = UpsertSuggestion(
    status=SuggestionAnswerStatus.SATISFIED,
    mechanism=UpsertMechanism.DUPLICATE_KEY_CLAUSE,
    target_mode=UpsertTargetMode.IMPLICIT,
)


class MariaDBUpsertSuggestionMixin:
    """Suggest MariaDB's ON DUPLICATE KEY plan, or refuse the intent."""

    def suggest_upsert(self, request: UpsertRequest) -> UpsertSuggestion:
        """Answer with MariaDB's conflict-clause plan, or refuse it."""
        if request.object_kind is ObjectKind.VIEW:
            return _NOT_WRITABLE
        if request.constraint is not None:
            return _CONSTRAINT_TARGET_REFUSED
        if request.target:
            return _NAMED_TARGET_REFUSED
        if request.action is ConflictAction.DO_NOTHING:
            return _DO_NOTHING_REFUSED
        if request.guarded_update:
            return _GUARDED_UPDATE_REFUSED
        return _ACCEPTED


__all__ = ["MariaDBUpsertSuggestionMixin"]
