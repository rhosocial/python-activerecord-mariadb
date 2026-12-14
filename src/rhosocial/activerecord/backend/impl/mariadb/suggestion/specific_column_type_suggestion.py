# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/specific_column_type_suggestion.py
"""MariaDB carries no backend-owned extra column classes."""

from rhosocial.activerecord.backend.suggestion.definitions.column_types import (
    SpecificColumnTypeRequest,
    SpecificColumnTypeSuggestion,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_SPECIFIC_COLUMN_TYPE_REQUEST = SpecificColumnTypeRequest()


class MariaDBSpecificColumnTypeSuggestionMixin:
    """The empty half of MariaDB's column-type answer."""

    def suggest_specific_column_types(
        self,
        request: SpecificColumnTypeRequest = _DEFAULT_SPECIFIC_COLUMN_TYPE_REQUEST,
    ) -> SpecificColumnTypeSuggestion:
        """No backend-owned specific column types."""
        return SpecificColumnTypeSuggestion.from_table({}, request)


__all__ = ["MariaDBSpecificColumnTypeSuggestionMixin"]
