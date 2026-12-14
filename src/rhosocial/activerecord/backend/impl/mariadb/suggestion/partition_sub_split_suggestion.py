# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_sub_split_suggestion.py
"""MariaDB's subpartition-split suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionSubSplitRequest,
    PartitionSubSplitSuggestion,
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

__all__ = ["MariaDBPartitionSubSplitSuggestionMixin"]


class MariaDBPartitionSubSplitSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionSubSplitSuggestionSupport`` for MariaDB."""

    def suggest_partition_sub_split(
        self, request: PartitionSubSplitRequest
    ) -> PartitionSubSplitSuggestion:
        """Carry a subpartition split by MariaDB's ``REORGANIZE PARTITION``."""
        word = _word(request.strategy)
        table = _table(self, request)
        source = request.source
        target = tuple(request.target or request.definitions)
        has_source = isinstance(source, str) and bool(source.strip())
        supported = (
            word in _RANGE_LIST_WORDS
            and self.supports_reorganize_partition()
            and self.supports_subpartitioning()
        )
        honoured = (
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.SOURCE] if has_source else [])
            + ([PartitionProperty.TARGET] if target else [])
        )
        reasons = {
            PartitionProperty.TABLE: "no target table was supplied",
            PartitionProperty.SOURCE: "no subpartition source was named",
            PartitionProperty.TARGET: "no replacement definitions were supplied",
        }
        if not supported or table is None or not has_source or not target:
            return _refused(
                PartitionSubSplitSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionSubSplitSuggestion,
            request,
            (MariaDBReorganizePartitionExpression(self, table, source, target),),
            honoured=honoured,
            reasons=reasons,
        )
