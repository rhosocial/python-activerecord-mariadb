# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_table_alter_suggestion.py
"""MariaDB's partition table-alter suggestion.

For HASH/KEY strategies, suggests COALESCE PARTITION; for RANGE/LIST,
suggests REMOVE PARTITIONING. Each is gated by the corresponding server
support probe and answers explicit ``False`` when withdrawn or unknown.
"""

from typing import TYPE_CHECKING

from ....suggestion import PartitionTableAlterSuggestion
from ..expression.operators.partition import (
    MariaDBCoalescePartitionExpression,
    MariaDBRemovePartitioningExpression,
)
from ._common import (
    _HASH_WORDS,
    _count,
    _MariaDBPartitionSuggestionBase,
    _properties,
    _table,
    _word,
)

if TYPE_CHECKING:  # pragma: no cover
    from ....expression.statements import PartitionByClause


class MariaDBPartitionTableAlterSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest COALESCE for HASH/KEY, REMOVE PARTITIONING for RANGE/LIST."""

    def suggest_partition_table_alter(
        self, strategy: "PartitionByClause", plan: object
    ) -> PartitionTableAlterSuggestion:
        """Suggest COALESCE for HASH/KEY, REMOVE PARTITIONING for RANGE/LIST."""
        word = _word(strategy)
        table = _table(self, plan)
        supported_word = word in _HASH_WORDS or word in (
            "RANGE",
            "RANGE COLUMNS",
            "LIST",
            "LIST COLUMNS",
        )
        reports = _properties(
            ("table", "strategy"),
            (["table"] if table is not None else []) + (["strategy"] if supported_word else []),
            {
                "table": "plan supplies no target table",
                "strategy": f"no in-place alteration for {word or 'this strategy'}",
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
                (MariaDBCoalescePartitionExpression(self, table, _count(plan)),),
                property_reports=reports,
            )
        if word in ("RANGE", "RANGE COLUMNS", "LIST", "LIST COLUMNS"):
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
