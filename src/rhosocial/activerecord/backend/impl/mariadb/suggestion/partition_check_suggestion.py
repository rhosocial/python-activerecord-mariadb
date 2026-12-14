# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_check_suggestion.py
"""MariaDB's ``CHECK PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionCheckRequest,
    PartitionCheckSuggestion,
)
from ..expression.operators.partition import MariaDBCheckPartitionExpression
from ._common import _MariaDBPartitionSuggestionBase, _named_operation

__all__ = ["MariaDBPartitionCheckSuggestionMixin"]


class MariaDBPartitionCheckSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionCheckSuggestionSupport`` for MariaDB."""

    def suggest_partition_check(self, request: PartitionCheckRequest) -> PartitionCheckSuggestion:
        """Check data and index consistency for the named partitions."""
        return _named_operation(
            self,
            request,
            PartitionCheckSuggestion,
            MariaDBCheckPartitionExpression,
            self.supports_check_partition,
        )
