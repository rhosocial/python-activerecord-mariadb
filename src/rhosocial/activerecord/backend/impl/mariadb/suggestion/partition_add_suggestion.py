# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_add_suggestion.py
"""MariaDB's partition add suggestion.

Suggests ``ALTER TABLE ... ADD PARTITION`` for a supported strategy, as a real
expression node. The strategy and the new definitions are read from the
caller's ``PartitionRequest``; an unsupported strategy (or withdrawn server
support) answers explicit ``False``.
"""

from ....suggestion import (
    PartitionAddSuggestion,
    PartitionProperty,
    PartitionRequest,
    partition_property_reports,
)
from ..expression.operators.partition import MariaDBAddPartitionExpression
from ._common import (
    _SUPPORTED,
    _definitions,
    _MariaDBPartitionSuggestionBase,
    _table,
    _word,
)


class MariaDBPartitionAddSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the ``ALTER TABLE ... ADD PARTITION`` statement."""

    def suggest_partition_add(self, request: PartitionRequest) -> PartitionAddSuggestion:
        """Suggest the ``ALTER TABLE ... ADD PARTITION`` statement."""
        word = _word(request.strategy)
        table = _table(self, request)
        definitions = _definitions(request)
        supported = word in _SUPPORTED and getattr(self, "supports_add_partition", lambda: True)()
        reports = partition_property_reports(
            request.requested,
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.DEFINITIONS] if definitions else []),
            {
                PartitionProperty.TABLE: "plan supplies no target table",
                PartitionProperty.DEFINITIONS: "plan supplies no partition definitions",
            },
        )
        if not supported:
            return PartitionAddSuggestion(
                False,
                reason=f"ADD PARTITION is unavailable for {word or 'this strategy'}",
                property_reports=reports,
            )
        if table is None:
            return PartitionAddSuggestion(
                False, reason="plan supplies no target table", property_reports=reports
            )
        if not definitions:
            return PartitionAddSuggestion(
                False, reason="plan supplies no partition definitions", property_reports=reports
            )
        return PartitionAddSuggestion(
            (MariaDBAddPartitionExpression(self, table, definitions),),
            property_reports=reports,
        )
