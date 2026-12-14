# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_repair_suggestion.py
"""MariaDB's ``REPAIR PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionRepairRequest,
    PartitionRepairSuggestion,
)
from ..expression.operators.partition import MariaDBRepairPartitionExpression
from ._common import _MariaDBPartitionSuggestionBase, _named_operation

__all__ = ["MariaDBPartitionRepairSuggestionMixin"]


class MariaDBPartitionRepairSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionRepairSuggestionSupport`` for MariaDB."""

    def suggest_partition_repair(
        self, request: PartitionRepairRequest
    ) -> PartitionRepairSuggestion:
        """Repair the named partitions."""
        return _named_operation(
            self,
            request,
            PartitionRepairSuggestion,
            MariaDBRepairPartitionExpression,
            self.supports_repair_partition,
        )
