# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/specific_column_type_suggestion.py
"""MariaDB carries no backend-owned extra column classes."""

from rhosocial.activerecord.backend.suggestion.definitions import SpecificColumnTypeSuggestion


class MariaDBSpecificColumnTypeSuggestionMixin:
    """The empty half of MariaDB's column-type answer."""

    def suggest_specific_column_types(self) -> SpecificColumnTypeSuggestion:
        """No backend-owned specific column types."""
        return SpecificColumnTypeSuggestion(table={})


__all__ = ["MariaDBSpecificColumnTypeSuggestionMixin"]
