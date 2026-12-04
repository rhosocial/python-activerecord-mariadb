# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_drop_suggestion.py
"""MariaDB's partition drop suggestion.

Suggests ``ALTER TABLE ... DROP PARTITION`` for a supported strategy, naming
the partitions from the plan or its definitions. An unsupported strategy (or
withdrawn server support) answers explicit ``False``.
"""

from typing import TYPE_CHECKING

from ....suggestion import PartitionDropSuggestion
from ..expression.operators.partition import MariaDBDropPartitionExpression
from ._common import (
    _SUPPORTED,
    _definitions,
    _MariaDBPartitionSuggestionBase,
    _names,
    _table,
    _word,
)

if TYPE_CHECKING:  # pragma: no cover
    from ....expression.statements import PartitionByClause


class MariaDBPartitionDropSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the ``ALTER TABLE ... DROP PARTITION`` statement."""

    def suggest_partition_drop(
        self, strategy: "PartitionByClause", plan: object
    ) -> PartitionDropSuggestion:
        """Suggest the ``ALTER TABLE ... DROP PARTITION`` statement."""
        word = _word(strategy)
        if word not in _SUPPORTED or not getattr(self, "supports_drop_partition", lambda: True)():
            return PartitionDropSuggestion(
                False, reason=f"DROP PARTITION is unavailable for {word or 'this strategy'}"
            )
        names = _names(plan, _definitions(plan))
        table = _table(self, plan)
        if table is None:
            return PartitionDropSuggestion(False, reason="plan supplies no target table")
        if not names:
            return PartitionDropSuggestion(False, reason="plan names no partitions to drop")
        return PartitionDropSuggestion((MariaDBDropPartitionExpression(self, table, names),))
