# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_optimize_suggestion.py
"""MariaDB's ``OPTIMIZE PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionOptimizeRequest,
    PartitionOptimizeSuggestion,
)
from ..expression.operators.partition import MariaDBOptimizePartitionExpression
from ._common import _MariaDBPartitionSuggestionBase, _named_operation

__all__ = ["MariaDBPartitionOptimizeSuggestionMixin"]


class MariaDBPartitionOptimizeSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionOptimizeSuggestionSupport`` for MariaDB."""

    def suggest_partition_optimize(
        self, request: PartitionOptimizeRequest
    ) -> PartitionOptimizeSuggestion:
        """Reclaim storage for the named partitions."""
        return _named_operation(
            self,
            request,
            PartitionOptimizeSuggestion,
            MariaDBOptimizePartitionExpression,
            self.supports_optimize_partition,
        )
