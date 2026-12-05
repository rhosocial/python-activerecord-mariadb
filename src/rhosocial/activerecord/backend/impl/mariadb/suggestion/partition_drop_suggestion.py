# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_drop_suggestion.py
"""MariaDB's partition drop suggestion.

Suggests ``ALTER TABLE ... DROP PARTITION`` for a supported strategy, naming
the partitions from the request or its definitions. An unsupported strategy
(or withdrawn server support) answers explicit ``False``.
"""

from ....suggestion import (
    PartitionDropSuggestion,
    PartitionProperty,
    PartitionRequest,
    partition_property_reports,
)
from ..expression.operators.partition import MariaDBDropPartitionExpression
from ._common import (
    _SUPPORTED,
    _definitions,
    _MariaDBPartitionSuggestionBase,
    _table,
    _word,
)


def _names(request: PartitionRequest, definitions: tuple) -> tuple:
    """The partitions to drop: the request's names, else its definitions'."""
    result = []
    for name in request.names:
        if isinstance(name, str):
            result.append(name)
        elif getattr(name, "name", None):
            result.append(name.name)
    if result:
        return tuple(result)
    return tuple(definition.name for definition in definitions if getattr(definition, "name", None))


class MariaDBPartitionDropSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the ``ALTER TABLE ... DROP PARTITION`` statement."""

    def suggest_partition_drop(self, request: PartitionRequest) -> PartitionDropSuggestion:
        """Suggest the ``ALTER TABLE ... DROP PARTITION`` statement."""
        word = _word(request.strategy)
        definitions = _definitions(request)
        names = _names(request, definitions)
        table = _table(self, request)
        supported = word in _SUPPORTED and getattr(self, "supports_drop_partition", lambda: True)()
        reports = partition_property_reports(
            request.requested,
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.NAMES] if names else []),
            {
                PartitionProperty.TABLE: "plan supplies no target table",
                PartitionProperty.NAMES: "plan names no partitions to drop",
            },
        )
        if not supported:
            return PartitionDropSuggestion(
                False,
                reason=f"DROP PARTITION is unavailable for {word or 'this strategy'}",
                property_reports=reports,
            )
        if table is None:
            return PartitionDropSuggestion(
                False, reason="plan supplies no target table", property_reports=reports
            )
        if not names:
            return PartitionDropSuggestion(
                False, reason="plan names no partitions to drop", property_reports=reports
            )
        return PartitionDropSuggestion(
            (MariaDBDropPartitionExpression(self, table, names),),
            property_reports=reports,
        )
