# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/create_table_layout_suggestion.py
"""MariaDB's CREATE TABLE layout suggestion.

MariaDB inlines both INDEX/KEY definitions and the table COMMENT in a single
CREATE TABLE statement. The answer is assembled from the dialect's own
capability probes rather than hardcoded, so a dialect that withdraws either
capability automatically falls back to the split layout.
"""

from __future__ import annotations

from rhosocial.activerecord.backend.suggestion.definitions.create_table_layout import (
    CreateTableLayoutProperty,
    CreateTableLayoutRequest,
    CreateTableLayoutStrategy,
    CreateTableLayoutSuggestion,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_CREATE_TABLE_LAYOUT_REQUEST = CreateTableLayoutRequest()


class MariaDBCreateTableLayoutSuggestionMixin:
    """Report the inline CREATE TABLE layout MariaDB can render.

    Deliberately a plain class, not a subclass of the runtime-checkable
    ``CreateTableLayoutSuggestionSupport`` Protocol: placing a Protocol in the
    dialect MRO ahead of ``SQLDialectBase`` swallows ``super().__init__()`` and
    leaves ``strict_validation`` unset. Duck typing satisfies the ``isinstance``
    protocol check without polluting the MRO.
    """

    def suggest_create_table_layout(
        self,
        request: CreateTableLayoutRequest = _DEFAULT_CREATE_TABLE_LAYOUT_REQUEST,
    ) -> CreateTableLayoutSuggestion:
        """Choose single or split from the two capability probes."""
        inline_index = bool(self.supports_inline_index())
        inline_comment = bool(self.supports_table_comment())
        strategy = (
            CreateTableLayoutStrategy.SINGLE
            if inline_index and inline_comment
            else CreateTableLayoutStrategy.SPLIT
        )
        honoured = []
        reasons = {}
        if inline_index:
            honoured.append(CreateTableLayoutProperty.INLINE_INDEX.value)
        else:
            reasons[CreateTableLayoutProperty.INLINE_INDEX.value] = (
                "this dialect cannot inline indexes into CREATE TABLE"
            )
        if inline_comment:
            honoured.append(CreateTableLayoutProperty.INLINE_COMMENT.value)
        else:
            reasons[CreateTableLayoutProperty.INLINE_COMMENT.value] = (
                "this dialect cannot inline comments into CREATE TABLE"
            )
        return CreateTableLayoutSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            strategy=strategy,
            inline_index=inline_index,
            inline_comment=inline_comment,
            property_reports=suggestion_property_reports(
                [property_.value for property_ in request.requested], honoured, reasons
            ),
        )


__all__ = ["MariaDBCreateTableLayoutSuggestionMixin"]
