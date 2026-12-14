# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_analyze_suggestion.py
"""MariaDB's ``ANALYZE PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionAnalyzeRequest,
    PartitionAnalyzeSuggestion,
)
from ..expression.operators.partition import MariaDBAnalyzePartitionExpression
from ._common import _MariaDBPartitionSuggestionBase, _named_operation

__all__ = ["MariaDBPartitionAnalyzeSuggestionMixin"]


class MariaDBPartitionAnalyzeSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionAnalyzeSuggestionSupport`` for MariaDB."""

    def suggest_partition_analyze(
        self, request: PartitionAnalyzeRequest
    ) -> PartitionAnalyzeSuggestion:
        """Refresh statistics for the named partitions."""
        return _named_operation(
            self,
            request,
            PartitionAnalyzeSuggestion,
            MariaDBAnalyzePartitionExpression,
            self.supports_analyze_partition,
        )
