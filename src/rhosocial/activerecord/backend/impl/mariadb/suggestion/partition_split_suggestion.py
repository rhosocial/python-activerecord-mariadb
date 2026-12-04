# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_split_suggestion.py
"""MariaDB's partition split suggestion.

Suggests ``ALTER TABLE ... REORGANIZE PARTITION ... INTO`` for a supported
strategy, deriving the source partition and the new definitions from the plan.
An unsupported strategy (or withdrawn server support) answers explicit
``False``.
"""

from typing import TYPE_CHECKING

from ....suggestion import PartitionSplitSuggestion
from ..expression.operators.partition import MariaDBReorganizePartitionExpression
from ._common import (
    _SUPPORTED,
    _field,
    _MariaDBPartitionSuggestionBase,
    _properties,
    _table,
    _word,
)

if TYPE_CHECKING:  # pragma: no cover
    from ....expression.statements import PartitionByClause


class MariaDBPartitionSplitSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the ``REORGANIZE PARTITION ... INTO`` statement."""

    def suggest_partition_split(
        self, strategy: "PartitionByClause", plan: object
    ) -> PartitionSplitSuggestion:
        """Suggest the ``ALTER TABLE ... REORGANIZE PARTITION ... INTO`` statement."""
        word = _word(strategy)
        table = _table(self, plan)
        target = _field(plan, ("partition", "partition_name", "source", "target"))
        into = _field(plan, ("into", "splits", "new_definitions"))
        supported = (
            word in _SUPPORTED and getattr(self, "supports_reorganize_partition", lambda: True)()
        )
        has_source = isinstance(target, str) and bool(target.strip())
        reports = _properties(
            ("table", "source", "target"),
            (["table"] if table is not None else [])
            + (["source"] if has_source else [])
            + (["target"] if into else []),
            {
                "table": "plan supplies no target table",
                "source": "plan names no partition to split",
                "target": "plan supplies no target definitions",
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
        if not into:
            return PartitionSplitSuggestion(
                False, reason="plan supplies no target definitions", property_reports=reports
            )
        return PartitionSplitSuggestion(
            (MariaDBReorganizePartitionExpression(self, table, target, tuple(into)),),
            property_reports=reports,
        )
