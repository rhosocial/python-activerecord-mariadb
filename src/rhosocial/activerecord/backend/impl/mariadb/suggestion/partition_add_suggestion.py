# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_add_suggestion.py
"""MariaDB's partition add suggestion.

Suggests ``ALTER TABLE ... ADD PARTITION`` for a supported strategy, as a real
expression node. The strategy and the new definitions are read from the
caller-owned plan; an unsupported strategy (or withdrawn server support)
answers explicit ``False``.
"""

from typing import TYPE_CHECKING

from ....suggestion import PartitionAddSuggestion
from ..expression.operators.partition import MariaDBAddPartitionExpression
from ._common import (
    _SUPPORTED,
    _definitions,
    _MariaDBPartitionSuggestionBase,
    _table,
    _word,
)

if TYPE_CHECKING:  # pragma: no cover
    from ....expression.statements import PartitionByClause


class MariaDBPartitionAddSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the ``ALTER TABLE ... ADD PARTITION`` statement."""

    def suggest_partition_add(
        self, strategy: "PartitionByClause", plan: object
    ) -> PartitionAddSuggestion:
        """Suggest the ``ALTER TABLE ... ADD PARTITION`` statement."""
        word = _word(strategy)
        if word not in _SUPPORTED or not getattr(self, "supports_add_partition", lambda: True)():
            return PartitionAddSuggestion(
                False, reason=f"ADD PARTITION is unavailable for {word or 'this strategy'}"
            )
        table = _table(self, plan)
        definitions = _definitions(plan)
        if table is None:
            return PartitionAddSuggestion(False, reason="plan supplies no target table")
        if not definitions:
            return PartitionAddSuggestion(False, reason="plan supplies no partition definitions")
        return PartitionAddSuggestion((MariaDBAddPartitionExpression(self, table, definitions),))
