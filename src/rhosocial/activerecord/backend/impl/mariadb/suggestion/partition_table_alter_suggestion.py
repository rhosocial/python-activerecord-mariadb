# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_table_alter_suggestion.py
"""MariaDB's partition table-alter suggestion.

For HASH/KEY strategies, suggests COALESCE PARTITION; for RANGE/LIST,
suggests REMOVE PARTITIONING. Each is gated by the corresponding server
support probe and answers explicit ``False`` when withdrawn or unknown.
"""

from ....suggestion import (
    PartitionProperty,
    PartitionRequest,
    PartitionTableAlterSuggestion,
    partition_property_reports,
)
from ..expression.operators.partition import (
    MariaDBCoalescePartitionExpression,
    MariaDBRemovePartitioningExpression,
)
from ._common import (
    _HASH_WORDS,
    _RANGE_LIST_WORDS,
    _count,
    _MariaDBPartitionSuggestionBase,
    _table,
    _word,
)


class MariaDBPartitionTableAlterSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest COALESCE for HASH/KEY, REMOVE PARTITIONING for RANGE/LIST."""

    def suggest_partition_table_alter(
        self, request: PartitionRequest
    ) -> PartitionTableAlterSuggestion:
        """Suggest COALESCE for HASH/KEY, REMOVE PARTITIONING for RANGE/LIST."""
        word = _word(request.strategy)
        table = _table(self, request)
        supported_word = word in _HASH_WORDS or word in _RANGE_LIST_WORDS
        reports = partition_property_reports(
            request.requested,
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.STRATEGY] if supported_word else [])
            + ([PartitionProperty.COUNT] if word in _HASH_WORDS else []),
            {
                PartitionProperty.TABLE: "plan supplies no target table",
                PartitionProperty.STRATEGY: f"no in-place alteration for {word or 'this strategy'}",
            },
        )
        if table is None:
            return PartitionTableAlterSuggestion(
                False, reason="plan supplies no target table", property_reports=reports
            )
        if word in _HASH_WORDS:
            if not getattr(self, "supports_coalesce_partition", lambda: True)():
                return PartitionTableAlterSuggestion(
                    False,
                    reason="COALESCE PARTITION is unavailable on this server",
                    property_reports=reports,
                )
            return PartitionTableAlterSuggestion(
                (MariaDBCoalescePartitionExpression(self, table, _count(request)),),
                property_reports=reports,
            )
        if word in _RANGE_LIST_WORDS:
            if not getattr(self, "supports_remove_partitioning", lambda: True)():
                return PartitionTableAlterSuggestion(
                    False,
                    reason="REMOVE PARTITIONING is unavailable on this server",
                    property_reports=reports,
                )
            return PartitionTableAlterSuggestion(
                (MariaDBRemovePartitioningExpression(self, table),),
                property_reports=reports,
            )
        return PartitionTableAlterSuggestion(
            False,
            reason=f"no in-place alteration for {word or 'this strategy'}",
            property_reports=reports,
        )
