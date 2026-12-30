# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/data_type_suggestion.py
"""MariaDB's suggested DDL declaration per framework-modelled Python type.

The DDL half of the type answer; :mod:`.column_type_suggestion` is the
operation half. The table itself stays in the compatibility module
:mod:`.data_type_suggestions` so its historical import path keeps working.
"""

import uuid

from rhosocial.activerecord.backend.suggestion.definitions.data_types import (
    DataTypeEntry,
    DataTypeRequest,
    DataTypeSuggestion,
    data_type_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    type_property_reports,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_DATA_TYPE_REQUEST = DataTypeRequest()


class MariaDBDataTypeSuggestionMixin:
    """MariaDB's answer to "what declaration does a bare field get here"."""

    def suggest_data_types(
        self, request: DataTypeRequest = _DEFAULT_DATA_TYPE_REQUEST
    ) -> DataTypeSuggestion:
        """The table in ``data_type_suggestions``, with UUID downgraded below 10.7.

        A UUID is native from 10.7 on. Before that the server has no ``UUID``
        type, so the suggestion falls back to ``VARCHAR(36)``: the text form is
        the storage every version accepts. The table is copied per call rather
        than mutated, so the per-version answer cannot leak into the next
        dialect created at a different version.
        """
        from rhosocial.activerecord.backend.expression.types import VarCharType

        from .data_type_suggestions import MARIADB_DATA_TYPE_SUGGESTIONS

        table = dict(MARIADB_DATA_TYPE_SUGGESTIONS)
        version = self._version
        if version is not None and tuple(version) < (10, 7):
            # The server has no UUID type before 10.7; its text form is the
            # storage every version accepts.
            table[uuid.UUID] = VarCharType(length=36)
        entries = {
            python_type: DataTypeEntry.valued(data_type) for python_type, data_type in table.items()
        }
        reports = type_property_reports(request.requested, request.requested)
        return data_type_answer(entries, request, DataTypeSuggestion, reports)


__all__ = ["MariaDBDataTypeSuggestionMixin"]
