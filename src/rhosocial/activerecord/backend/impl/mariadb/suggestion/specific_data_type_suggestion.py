# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/specific_data_type_suggestion.py
"""MariaDB carries no backend-owned extra value types."""

from rhosocial.activerecord.backend.suggestion.definitions import SpecificDataTypeSuggestion


class MariaDBSpecificDataTypeSuggestionMixin:
    """The empty half of MariaDB's DDL data-type answer."""

    def suggest_specific_data_types(self) -> SpecificDataTypeSuggestion:
        """No backend-owned value types beyond the framework's own list."""
        return SpecificDataTypeSuggestion(table={})


__all__ = ["MariaDBSpecificDataTypeSuggestionMixin"]
