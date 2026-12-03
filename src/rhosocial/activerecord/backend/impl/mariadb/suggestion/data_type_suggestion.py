# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/data_type_suggestion.py
"""MariaDB's suggested DDL declaration per framework-modelled Python type.

The DDL half of the type answer; :mod:`.column_type_suggestion` is the
operation half. The table itself stays in the compatibility module
:mod:`.data_type_suggestions` so its historical import path keeps working.
"""

import uuid

from rhosocial.activerecord.backend.suggestion.definitions import DataTypeSuggestion


class MariaDBDataTypeSuggestionMixin:
    """MariaDB's answer to "what declaration does a bare field get here"."""

    def suggest_data_types(self) -> DataTypeSuggestion:
        """The table in ``data_type_suggestions``, with UUID downgraded below 10.7.

        A UUID is native from 10.7 on. Before that the server has no ``UUID``
        type, so the suggestion falls back to ``VARCHAR(36)``: the text form is
        the storage every version accepts. The table is copied per call rather
        than mutated, so the per-version answer cannot leak into the next
        dialect built at a different version.
        """
        from .data_type_suggestions import MARIADB_DATA_TYPE_SUGGESTIONS
        from rhosocial.activerecord.backend.expression.types import VarCharType

        table = dict(MARIADB_DATA_TYPE_SUGGESTIONS)
        version = getattr(self, "_version", None)
        if version is not None and tuple(version) < (10, 7):
            # The server has no UUID type before 10.7; its text form is the
            # storage every version accepts.
            table[uuid.UUID] = VarCharType(length=36)
        return DataTypeSuggestion(table=table)


__all__ = ["MariaDBDataTypeSuggestionMixin"]
