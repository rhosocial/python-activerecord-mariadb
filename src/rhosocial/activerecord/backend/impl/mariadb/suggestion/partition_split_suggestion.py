# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_split_suggestion.py
"""MariaDB's partition-split suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionSplitRequest,
    PartitionSplitSuggestion,
)
from ..expression.operators.partition import MariaDBReorganizePartitionExpression
from ._common import (
    _RANGE_LIST_WORDS,
    _MariaDBPartitionSuggestionBase,
    _refused,
    _table,
    _valued,
    _word,
)

__all__ = ["MariaDBPartitionSplitSuggestionMixin"]


class MariaDBPartitionSplitSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionSplitSuggestionSupport`` for MariaDB."""

    def suggest_partition_split(self, request: PartitionSplitRequest) -> PartitionSplitSuggestion:
        """Spell a split as ``REORGANIZE PARTITION ... INTO``."""
        word = _word(request.strategy)
        table = _table(self, request)
        source = request.source
        target = tuple(request.target or request.definitions)
        has_source = isinstance(source, str) and bool(source.strip())
        supported = word in _RANGE_LIST_WORDS and self.supports_reorganize_partition()
        honoured = (
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.SOURCE] if has_source else [])
            + ([PartitionProperty.TARGET] if target else [])
        )
        reasons = {
            PartitionProperty.TABLE: "no target table was supplied",
            PartitionProperty.SOURCE: "no partition to split was named",
            PartitionProperty.TARGET: "no replacement definitions were supplied",
        }
        if not supported or table is None or not has_source or not target:
            return _refused(
                PartitionSplitSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionSplitSuggestion,
            request,
            (MariaDBReorganizePartitionExpression(self, table, source, target),),
            honoured=honoured,
            reasons=reasons,
        )
