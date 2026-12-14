# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/data_adapter_suggestion.py
"""MariaDB's type-adapter suggestion table."""

from __future__ import annotations

import logging
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from uuid import UUID

from rhosocial.activerecord.backend.suggestion.definitions.data_adapters import (
    DataAdapterEntry,
    DataAdapterRequest,
    DataAdapterSuggestion,
    data_adapter_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    TypeFallback,
    type_property_reports,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_DATA_ADAPTER_REQUEST = DataAdapterRequest()


class MariaDBDataAdapterSuggestionMixin:
    """MariaDB's answer to "which Python values can this backend adapt"."""

    def suggest_data_adapters(
        self, request: DataAdapterRequest = _DEFAULT_DATA_ADAPTER_REQUEST
    ) -> DataAdapterSuggestion:
        """Provide type adapter suggestions for MariaDB.

        The portable framework defaults are the base; MariaDB merges its own
        pairs on top, including the neutral families it carries as TEXT/BLOB
        text. Core no longer supplies a default table, so the portable mappings
        are resolved against this backend's adapter registry here.

        A pair this backend asked for and could not resolve is an **explicit
        refusal entry**, not the same absence as a natively-bound type: an
        absent key means the driver binds the value untouched, while a refused
        entry says there is a value that needs adapting and no adapter exists.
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
        from rhosocial.activerecord.backend.adapters.portable import (
            PORTABLE_TYPE_MAPPINGS,
        )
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

        merged = merge_adapter_suggestions(base, type_mappings, self.adapter_registry)
        entries = {}
        for python_type, pair in merged.items():
            entries[python_type] = DataAdapterEntry.valued(*pair)
        for python_type, db_type in type_mappings:
            if python_type in merged:
                continue
            self.log(
                logging.DEBUG,
                f"No adapter found for ({python_type.__name__}, {db_type.__name__}). "
                "Suggestion will not be provided for this type.",
            )
            entries[python_type] = DataAdapterEntry.refused(
                (
                    TypeFallback.SUPPLY_DECLARATION,
                    TypeFallback.NATIVE_PASSTHROUGH,
                ),
                f"no adapter is registered for ({python_type.__name__}, "
                f"{db_type.__name__}); declare one with UseAdapter or let the "
                "driver bind it natively",
            )
        reports = type_property_reports(request.requested, request.requested)
        return data_adapter_answer(entries, request, DataAdapterSuggestion, reports)


__all__ = ["MariaDBDataAdapterSuggestionMixin"]
