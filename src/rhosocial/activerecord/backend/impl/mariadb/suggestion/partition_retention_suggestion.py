# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_retention_suggestion.py
"""MariaDB's cutoff-driven partition-retention suggestion."""

from __future__ import annotations

from ....suggestion import PartitionOperation, PartitionProperty, PartitionRetentionSuggestion
from ..expression.operators.partition import MariaDBDropPartitionExpression
from ._common import (
    _RANGE_WORDS,
    _MariaDBPartitionSuggestionBase,
    _absent,
    _capability,
    _definitions,
    _refused,
    _table,
    _valued,
    _word,
)

__all__ = ["MariaDBPartitionRetentionSuggestionMixin"]


def _upper_bound(definition):
    """Return a comparable RANGE upper bound, or ``None`` when it is not dated."""
    less_than = getattr(definition, "less_than", None)
    if not isinstance(less_than, (list, tuple)) or not less_than:
        return None
    return getattr(less_than[-1], "value", None)


class MariaDBPartitionRetentionSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionRetentionSuggestionSupport`` for MariaDB."""

    def suggest_partition_retention(self, request) -> PartitionRetentionSuggestion:
        """Return one ``DROP PARTITION`` per RANGE partition at or below cutoff."""
        word = _word(request.strategy)
        cutoff = request.cutoff
        table = _table(self, request)
        definitions = _definitions(request)
        supported = word in _RANGE_WORDS and _capability(self, "supports_drop_partition")
        honoured = (
            ([PartitionProperty.STRATEGY] if word in _RANGE_WORDS else [])
            + ([PartitionProperty.CUTOFF] if cutoff is not None else [])
            + ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.DEFINITIONS] if definitions else [])
        )
        reasons = {
            PartitionProperty.STRATEGY: f"retention needs RANGE, not {word or 'none'}",
            PartitionProperty.CUTOFF: "retention needs a cutoff",
            PartitionProperty.TABLE: "no target table was supplied",
            PartitionProperty.DEFINITIONS: "no partition definitions were supplied",
        }
        if not supported or cutoff is None:
            return _refused(
                PartitionRetentionSuggestion,
                request,
                alternatives=(PartitionOperation.RETENTION,),
                honoured=honoured,
                reasons=reasons,
            )
        candidates = []
        for definition in definitions:
            bound = _upper_bound(definition)
            if bound is None:
                continue
            try:
                expired = bound <= cutoff
            except TypeError:
                continue
            if expired:
                candidates.append(definition)
        if not candidates:
            return _absent(
                PartitionRetentionSuggestion,
                request,
                honoured=honoured,
                reasons=reasons,
            )
        if table is None:
            return _refused(
                PartitionRetentionSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionRetentionSuggestion,
            request,
            tuple(
                MariaDBDropPartitionExpression(self, table, (definition.name,))
                for definition in candidates
            ),
            honoured=honoured,
            reasons=reasons,
        )
