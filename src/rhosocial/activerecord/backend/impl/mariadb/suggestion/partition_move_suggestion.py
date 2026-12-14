# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_move_suggestion.py
"""MariaDB's answer to a partition-move request."""

from __future__ import annotations

from ....suggestion import (
    PartitionMoveRequest,
    PartitionMoveSuggestion,
    PartitionOperation,
)
from ._common import _MariaDBPartitionSuggestionBase, _unsupported

__all__ = ["MariaDBPartitionMoveSuggestionMixin"]


class MariaDBPartitionMoveSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionMoveSuggestionSupport`` with a typed refusal."""

    def suggest_partition_move(self, request: PartitionMoveRequest) -> PartitionMoveSuggestion:
        """MariaDB has no partition-storage ``MOVE`` statement."""
        return _unsupported(
            PartitionMoveSuggestion,
            request,
            "MariaDB has no MOVE PARTITION statement",
            (PartitionOperation.REBUILD,),
        )
