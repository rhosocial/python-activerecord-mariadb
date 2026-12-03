# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/data_adapter_suggestion.py
"""MariaDB's type-adapter suggestion table."""

import logging
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from uuid import UUID

from rhosocial.activerecord.backend.suggestion.definitions import DataAdapterSuggestion


class MariaDBDataAdapterSuggestionMixin:
    """MariaDB's answer to "which Python values can this backend adapt"."""

    def suggest_data_adapters(self) -> DataAdapterSuggestion:
        """Provide type adapter suggestions for MariaDB.

        The portable framework defaults are the base; MariaDB merges its own
        pairs on top, including the neutral families it carries as TEXT/BLOB
        text. Core no longer supplies a default table, so the portable mappings
        are resolved against this backend's adapter registry here.
        """
        from rhosocial.activerecord.backend.adapters import (
            BitString,
            Geometry,
            IPAddress,
            MacAddress,
            Multirange,
            Range,
            Vector,
        )
        from rhosocial.activerecord.backend.adapters.portable import PORTABLE_TYPE_MAPPINGS
        from rhosocial.activerecord.backend.base.type_adaption import (
            merge_adapter_suggestions,
        )

        base = merge_adapter_suggestions({}, PORTABLE_TYPE_MAPPINGS, self.adapter_registry)

        type_mappings = [
            (bool, int),
            (datetime, str),
            (date, str),
            (time, str),
            (Decimal, float),
            (UUID, str),
            (dict, str),
            (list, str),
            (Enum, str),
            (set, str),
            (frozenset, str),
            # Neutral families: MariaDB carries them as TEXT/BLOB text.
            (Geometry, str),
            (Vector, str),
            (BitString, str),
            (Range, str),
            (Multirange, str),
            (MacAddress, str),
            (IPAddress, str),
        ]

        suggestions = merge_adapter_suggestions(base, type_mappings, self.adapter_registry)
        for py_type, db_type in type_mappings:
            if py_type not in suggestions:
                self.log(
                    logging.DEBUG,
                    f"No adapter found for ({py_type.__name__}, {db_type.__name__}). "
                    "Suggestion will not be provided for this type.",
                )
        return DataAdapterSuggestion(table=suggestions)


__all__ = ["MariaDBDataAdapterSuggestionMixin"]
