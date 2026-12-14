# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_attach_suggestion.py
"""MariaDB's answer to a partition-attach request."""

from __future__ import annotations

from ....suggestion import (
    PartitionAttachRequest,
    PartitionAttachSuggestion,
    PartitionOperation,
)
from ._common import _MariaDBPartitionSuggestionBase, _unsupported

__all__ = ["MariaDBPartitionAttachSuggestionMixin"]


class MariaDBPartitionAttachSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionAttachSuggestionSupport`` with a typed refusal."""

    def suggest_partition_attach(
        self, request: PartitionAttachRequest
    ) -> PartitionAttachSuggestion:
        """MariaDB has no ``ATTACH PARTITION``; EXCHANGE is the closest intent."""
        return _unsupported(
            PartitionAttachSuggestion,
            request,
            "MariaDB has no ATTACH PARTITION statement",
            (PartitionOperation.EXCHANGE,),
        )
