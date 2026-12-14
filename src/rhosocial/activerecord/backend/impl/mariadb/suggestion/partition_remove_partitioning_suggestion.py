# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_remove_partitioning_suggestion.py
"""MariaDB's ``REMOVE PARTITIONING`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionRemovePartitioningRequest,
    PartitionRemovePartitioningSuggestion,
)
from ..expression.operators.partition import MariaDBRemovePartitioningExpression
from ._common import (
    _SUPPORTED,
    _MariaDBPartitionSuggestionBase,
    _refused,
    _table,
    _valued,
    _word,
)

__all__ = ["MariaDBPartitionRemovePartitioningSuggestionMixin"]


class MariaDBPartitionRemovePartitioningSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionRemovePartitioningSuggestionSupport`` for MariaDB."""

    def suggest_partition_remove_partitioning(
        self, request: PartitionRemovePartitioningRequest
    ) -> PartitionRemovePartitioningSuggestion:
        """Remove partitioning in place while preserving the table's rows."""
        word = _word(request.strategy)
        table = _table(self, request)
        supported = word in _SUPPORTED and self.supports_remove_partitioning()
        honoured = [PartitionProperty.TABLE] if table is not None else []
        reasons = {PartitionProperty.TABLE: "no target table was supplied"}
        if not supported or table is None:
            return _refused(
                PartitionRemovePartitioningSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionRemovePartitioningSuggestion,
            request,
            (MariaDBRemovePartitioningExpression(self, table),),
            honoured=honoured,
            reasons=reasons,
        )
