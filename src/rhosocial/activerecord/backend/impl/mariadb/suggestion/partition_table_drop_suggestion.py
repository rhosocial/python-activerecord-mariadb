# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_table_drop_suggestion.py
"""MariaDB's whole-partitioned-table drop suggestion."""

from __future__ import annotations

from ....expression.objects import Table
from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionTableDropSuggestion,
    SuggestionAnswerStatus,
    partition_property_reports,
)
from ..expression.operators.partition import MariaDBRemovePartitioningExpression

__all__ = ["MariaDBPartitionTableDropSuggestionMixin"]


class MariaDBPartitionTableDropSuggestionMixin:
    """Remove partitioning first, then reuse this backend's DROP TABLE answer."""

    def suggest_partition_table_drop(self, request) -> PartitionTableDropSuggestion:
        answer = self.suggest_drop_table(request)
        refused = answer.status is SuggestionAnswerStatus.REFUSED
        table = request.table
        operations = []
        honoured = []
        if refused:
            alternatives = (PartitionOperation.TABLE_DROP,)
        else:
            alternatives = ()
            honoured.append(PartitionProperty.TABLE)
            if isinstance(table, Table) and self.supports_remove_partitioning():
                operations.append(MariaDBRemovePartitioningExpression(self, table))
            operations.extend(answer.statements)
        return PartitionTableDropSuggestion(
            status=answer.status,
            state=answer.state,
            operations=tuple(operations),
            alternatives=alternatives,
            property_reports=partition_property_reports(
                request.requested,
                honoured,
                {
                    name: "no target table was supplied"
                    for name in request.requested
                },
            ),
        )
