# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_rebuild_suggestion.py
"""MariaDB's ``REBUILD PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionRebuildRequest,
    PartitionRebuildSuggestion,
)
from ..expression.operators.partition import MariaDBRebuildPartitionExpression
from ._common import _MariaDBPartitionSuggestionBase, _named_operation

__all__ = ["MariaDBPartitionRebuildSuggestionMixin"]


class MariaDBPartitionRebuildSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionRebuildSuggestionSupport`` for MariaDB."""

    def suggest_partition_rebuild(
        self, request: PartitionRebuildRequest
    ) -> PartitionRebuildSuggestion:
        """Rebuild storage for the named partitions."""
        return _named_operation(
            self,
            request,
            PartitionRebuildSuggestion,
            MariaDBRebuildPartitionExpression,
            self.supports_rebuild_partition,
        )
