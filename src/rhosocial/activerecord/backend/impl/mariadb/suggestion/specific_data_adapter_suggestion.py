# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/specific_data_adapter_suggestion.py
"""MariaDB carries no backend-owned extra adapter types."""

from rhosocial.activerecord.backend.suggestion.definitions.data_adapters import (
    SpecificDataAdapterRequest,
    SpecificDataAdapterSuggestion,
    data_adapter_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    type_property_reports,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_SPECIFIC_DATA_ADAPTER_REQUEST = SpecificDataAdapterRequest()


class MariaDBSpecificDataAdapterSuggestionMixin:
    """The empty half of MariaDB's adapter answer."""

    def suggest_specific_data_adapters(
        self,
        request: SpecificDataAdapterRequest = _DEFAULT_SPECIFIC_DATA_ADAPTER_REQUEST,
    ) -> SpecificDataAdapterSuggestion:
        """No backend-owned extra adapter types."""
        reports = type_property_reports(request.requested, request.requested)
        return data_adapter_answer({}, request, SpecificDataAdapterSuggestion, reports)


__all__ = ["MariaDBSpecificDataAdapterSuggestionMixin"]
