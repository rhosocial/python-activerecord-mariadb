# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/extra_data_adapter_suggestion.py
"""MariaDB carries no backend-owned extra adapter types."""

from rhosocial.activerecord.backend.suggestion.definitions import ExtraDataAdapterSuggestion


class MariaDBExtraDataAdapterSuggestionMixin:
    """The empty half of MariaDB's adapter answer."""

    def suggest_extra_data_adapters(self) -> ExtraDataAdapterSuggestion:
        """No backend-owned extra adapter types."""
        return ExtraDataAdapterSuggestion(table={})


__all__ = ["MariaDBExtraDataAdapterSuggestionMixin"]
