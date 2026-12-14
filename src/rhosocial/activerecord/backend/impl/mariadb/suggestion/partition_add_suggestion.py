# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_add_suggestion.py
"""MariaDB's ``ADD PARTITION`` suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionAddRequest,
    PartitionAddSuggestion,
    PartitionOperation,
    PartitionProperty,
)
from ..expression.operators.partition import MariaDBAddPartitionExpression
from ._common import (
    _RANGE_LIST_WORDS,
    _definitions,
    _MariaDBPartitionSuggestionBase,
    _refused,
    _table,
    _valued,
    _word,
)

__all__ = ["MariaDBPartitionAddSuggestionMixin"]


class MariaDBPartitionAddSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionAddSuggestionSupport`` for MariaDB."""

    def suggest_partition_add(self, request: PartitionAddRequest) -> PartitionAddSuggestion:
        """Return ``ALTER TABLE ... ADD PARTITION`` for RANGE/LIST definitions."""
        word = _word(request.strategy)
        table = _table(self, request)
        definitions = _definitions(request)
        supported = word in _RANGE_LIST_WORDS and self.supports_add_partition()
        honoured = ([PartitionProperty.TABLE] if table is not None else []) + (
            [PartitionProperty.DEFINITIONS] if definitions else []
        )
        reasons = {
            PartitionProperty.TABLE: "no target table was supplied",
            PartitionProperty.DEFINITIONS: "no partition definitions were supplied",
            PartitionProperty.SOURCE: "ADD PARTITION does not consume a source partition",
            PartitionProperty.SUBPARTITION: "ADD PARTITION takes complete definitions",
        }
        if not supported or table is None or not definitions:
            return _refused(
                PartitionAddSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionAddSuggestion,
            request,
            (MariaDBAddPartitionExpression(self, table, definitions),),
            honoured=honoured,
            reasons=reasons,
        )
