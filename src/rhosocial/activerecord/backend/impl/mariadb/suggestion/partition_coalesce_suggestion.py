# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_coalesce_suggestion.py
"""MariaDB's ``COALESCE PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionCoalesceRequest,
    PartitionCoalesceSuggestion,
    PartitionOperation,
    PartitionProperty,
)
from ..expression.operators.partition import MariaDBCoalescePartitionExpression
from ._common import (
    _HASH_WORDS,
    _count,
    _MariaDBPartitionSuggestionBase,
    _refused,
    _table,
    _valued,
    _word,
)

__all__ = ["MariaDBPartitionCoalesceSuggestionMixin"]


class MariaDBPartitionCoalesceSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionCoalesceSuggestionSupport`` for MariaDB."""

    def suggest_partition_coalesce(
        self, request: PartitionCoalesceRequest
    ) -> PartitionCoalesceSuggestion:
        """Reduce a HASH/KEY table's partition count in place."""
        word = _word(request.strategy)
        table = _table(self, request)
        supported = word in _HASH_WORDS and self.supports_coalesce_partition()
        honoured = ([PartitionProperty.TABLE] if table is not None else []) + (
            [PartitionProperty.COUNT] if word in _HASH_WORDS else []
        )
        reasons = {
            PartitionProperty.TABLE: "no target table was supplied",
            PartitionProperty.COUNT: "COALESCE needs a HASH or KEY partition scheme",
        }
        if not supported or table is None:
            alternatives = (
                (PartitionOperation.REMOVE_PARTITIONING,)
                if word not in _HASH_WORDS
                else (PartitionOperation.BUILD,)
            )
            return _refused(
                PartitionCoalesceSuggestion,
                request,
                alternatives=alternatives,
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionCoalesceSuggestion,
            request,
            (MariaDBCoalescePartitionExpression(self, table, _count(request)),),
            honoured=honoured,
            reasons=reasons,
        )
