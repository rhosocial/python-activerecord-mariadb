# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_detach_suggestion.py
"""MariaDB's answer to a partition-detach request."""

from __future__ import annotations

from ....suggestion import (
    PartitionDetachRequest,
    PartitionDetachSuggestion,
    PartitionOperation,
)
from ._common import _MariaDBPartitionSuggestionBase, _unsupported

__all__ = ["MariaDBPartitionDetachSuggestionMixin"]


class MariaDBPartitionDetachSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionDetachSuggestionSupport`` with a typed refusal."""

    def suggest_partition_detach(
        self, request: PartitionDetachRequest
    ) -> PartitionDetachSuggestion:
        """MariaDB has no ``DETACH PARTITION``; EXCHANGE is the closest intent."""
        return _unsupported(
            PartitionDetachSuggestion,
            request,
            "MariaDB has no DETACH PARTITION statement",
            (PartitionOperation.EXCHANGE,),
        )
