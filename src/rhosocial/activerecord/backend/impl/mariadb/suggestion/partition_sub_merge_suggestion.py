# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_sub_merge_suggestion.py
"""MariaDB's subpartition-merge suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionSubMergeRequest,
    PartitionSubMergeSuggestion,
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

__all__ = ["MariaDBPartitionSubMergeSuggestionMixin"]


class MariaDBPartitionSubMergeSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionSubMergeSuggestionSupport`` for MariaDB."""

    def suggest_partition_sub_merge(
        self, request: PartitionSubMergeRequest
    ) -> PartitionSubMergeSuggestion:
        """Carry a subpartition merge by MariaDB's ``REORGANIZE PARTITION``."""
        word = _word(request.strategy)
        table = _table(self, request)
        names = tuple(name for name in request.names if isinstance(name, str) and name.strip())
        target = tuple(request.target)
        supported = (
            word in _RANGE_LIST_WORDS
            and self.supports_reorganize_partition()
            and self.supports_subpartitioning()
        )
        honoured = (
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.NAMES] if names else [])
            + ([PartitionProperty.TARGET] if target else [])
        )
        reasons = {
            PartitionProperty.TABLE: "no target table was supplied",
            PartitionProperty.NAMES: "no source subpartitions were named",
            PartitionProperty.TARGET: "no replacement definition was supplied",
        }
        if not supported or table is None or not names or not target:
            return _refused(
                PartitionSubMergeSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionSubMergeSuggestion,
            request,
            (MariaDBReorganizePartitionExpression(self, table, names, target),),
            honoured=honoured,
            reasons=reasons,
        )
