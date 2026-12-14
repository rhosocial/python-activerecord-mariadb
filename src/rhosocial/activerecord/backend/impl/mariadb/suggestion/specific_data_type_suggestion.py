# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/specific_data_type_suggestion.py
"""MariaDB carries no backend-owned extra value types."""

from rhosocial.activerecord.backend.suggestion.definitions.data_types import (
    SpecificDataTypeRequest,
    SpecificDataTypeSuggestion,
    data_type_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    type_property_reports,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_SPECIFIC_DATA_TYPE_REQUEST = SpecificDataTypeRequest()


class MariaDBSpecificDataTypeSuggestionMixin:
    """The empty half of MariaDB's DDL data-type answer."""

    def suggest_specific_data_types(
        self,
        request: SpecificDataTypeRequest = _DEFAULT_SPECIFIC_DATA_TYPE_REQUEST,
    ) -> SpecificDataTypeSuggestion:
        """No backend-owned value types beyond the framework's own list."""
        reports = type_property_reports(request.requested, request.requested)
        return data_type_answer({}, request, SpecificDataTypeSuggestion, reports)


__all__ = ["MariaDBSpecificDataTypeSuggestionMixin"]
