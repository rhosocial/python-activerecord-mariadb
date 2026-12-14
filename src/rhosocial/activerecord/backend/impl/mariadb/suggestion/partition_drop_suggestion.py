# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_drop_suggestion.py
"""MariaDB's ``DROP PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionDropRequest,
    PartitionDropSuggestion,
)
from ..expression.operators.partition import MariaDBDropPartitionExpression
from ._common import (
    _RANGE_LIST_WORDS,
    _MariaDBPartitionSuggestionBase,
    _named_operation,
)

__all__ = ["MariaDBPartitionDropSuggestionMixin"]


class MariaDBPartitionDropSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionDropSuggestionSupport`` for MariaDB."""

    def suggest_partition_drop(self, request: PartitionDropRequest) -> PartitionDropSuggestion:
        """Drop named RANGE/LIST partitions, or report an empty request."""
        return _named_operation(
            self,
            request,
            PartitionDropSuggestion,
            MariaDBDropPartitionExpression,
            self.supports_drop_partition,
            strategies=_RANGE_LIST_WORDS,
        )
