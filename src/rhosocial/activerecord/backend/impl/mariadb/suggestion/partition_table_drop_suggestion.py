# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_table_drop_suggestion.py
"""MariaDB's partition table-drop suggestion.

Dropping the whole table first removes partitioning where the server supports
it, then drops the table. The plan's target table is resolved by the shared
helper; the operation chain is real expression nodes.
"""

from typing import TYPE_CHECKING

from ....expression import DropTableStatement
from ....suggestion import PartitionTableDropSuggestion
from ..expression.operators.partition import MariaDBRemovePartitioningExpression
from ._common import _MariaDBPartitionSuggestionBase, _properties, _table

if TYPE_CHECKING:  # pragma: no cover
    from ....expression.statements import PartitionByClause


class MariaDBPartitionTableDropSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest dropping the whole table; unpartition first where possible."""

    def suggest_partition_table_drop(
        self, strategy: "PartitionByClause", plan: object
    ) -> PartitionTableDropSuggestion:
        """Suggest dropping the whole table; unpartition first where possible."""
        table = _table(self, plan)
        reports = _properties(
            ("table",),
            ["table"] if table is not None else [],
            {"table": "plan supplies no target table"},
        )
        if table is None:
            return PartitionTableDropSuggestion(
                False, reason="plan supplies no target table", property_reports=reports
            )
        operations = []
        if getattr(self, "supports_remove_partitioning", lambda: True)():
            operations.append(MariaDBRemovePartitioningExpression(self, table))
        operations.append(DropTableStatement(self, table))
        return PartitionTableDropSuggestion(tuple(operations), property_reports=reports)
