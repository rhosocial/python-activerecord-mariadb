# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_split_suggestion.py
"""MariaDB's partition split suggestion.

Suggests ``ALTER TABLE ... REORGANIZE PARTITION ... INTO`` for a supported
strategy, deriving the source partition and the new definitions from the
request. An unsupported strategy (or withdrawn server support) answers
explicit ``False``.
"""

from ....suggestion import (
    PartitionProperty,
    PartitionRequest,
    PartitionSplitSuggestion,
    partition_property_reports,
)
from ..expression.operators.partition import MariaDBReorganizePartitionExpression
from ._common import _SUPPORTED, _MariaDBPartitionSuggestionBase, _table, _word


class MariaDBPartitionSplitSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the ``REORGANIZE PARTITION ... INTO`` statement."""

    def suggest_partition_split(self, request: PartitionRequest) -> PartitionSplitSuggestion:
        """Suggest the ``ALTER TABLE ... REORGANIZE PARTITION ... INTO`` statement."""
        word = _word(request.strategy)
        table = _table(self, request)
        source = request.source
        target = tuple(request.target)
        supported = (
            word in _SUPPORTED and getattr(self, "supports_reorganize_partition", lambda: True)()
        )
        has_source = isinstance(source, str) and bool(source.strip())
        reports = partition_property_reports(
            request.requested,
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.SOURCE] if has_source else [])
            + ([PartitionProperty.TARGET] if target else []),
            {
                PartitionProperty.TABLE: "plan supplies no target table",
                PartitionProperty.SOURCE: "plan names no partition to split",
                PartitionProperty.TARGET: "plan supplies no target definitions",
            },
        )
        if not supported:
            return PartitionSplitSuggestion(
                False,
                reason=f"REORGANIZE PARTITION is unavailable for {word or 'this strategy'}",
                property_reports=reports,
            )
        if table is None:
            return PartitionSplitSuggestion(
                False, reason="plan supplies no target table", property_reports=reports
            )
        if not has_source:
            return PartitionSplitSuggestion(
                False, reason="plan names no partition to split", property_reports=reports
            )
        if not target:
            return PartitionSplitSuggestion(
                False, reason="plan supplies no target definitions", property_reports=reports
            )
        return PartitionSplitSuggestion(
            (MariaDBReorganizePartitionExpression(self, table, source, target),),
            property_reports=reports,
        )
