# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/specific_data_adapter_suggestion.py
"""MariaDB carries no backend-owned extra adapter types."""

from rhosocial.activerecord.backend.suggestion.definitions import SpecificDataAdapterSuggestion


class MariaDBSpecificDataAdapterSuggestionMixin:
    """The empty half of MariaDB's adapter answer."""

    def suggest_specific_data_adapters(self) -> SpecificDataAdapterSuggestion:
        """No backend-owned extra adapter types."""
        return SpecificDataAdapterSuggestion(table={})


__all__ = ["MariaDBSpecificDataAdapterSuggestionMixin"]
