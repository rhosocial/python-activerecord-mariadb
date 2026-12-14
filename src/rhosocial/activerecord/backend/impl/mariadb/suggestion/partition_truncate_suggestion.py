# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_truncate_suggestion.py
"""MariaDB's ``TRUNCATE PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionTruncateRequest,
    PartitionTruncateSuggestion,
)
from ..expression.operators.partition import MariaDBTruncatePartitionExpression
from ._common import _MariaDBPartitionSuggestionBase, _named_operation

__all__ = ["MariaDBPartitionTruncateSuggestionMixin"]


class MariaDBPartitionTruncateSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionTruncateSuggestionSupport`` for MariaDB."""

    def suggest_partition_truncate(
        self, request: PartitionTruncateRequest
    ) -> PartitionTruncateSuggestion:
        """Empty the named partitions while retaining their definitions."""
        return _named_operation(
            self,
            request,
            PartitionTruncateSuggestion,
            MariaDBTruncatePartitionExpression,
            self.supports_truncate_partition,
        )
