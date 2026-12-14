# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/storage_engine_suggestion.py
"""MariaDB's storage-engine suggestion."""

from __future__ import annotations

from typing import Tuple

from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion.definitions.table_options import (
    StorageEngineProfile,
    StorageEngineProperty,
    StorageEngineRequest,
    StorageEngineSuggestion,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_STORAGE_ENGINE_REQUEST = StorageEngineRequest()

#: The engines this dialect is willing to recommend, best first, as
#: ``(engine, transactional, foreign_keys, row_locks, crash_safe)`` facts.
#: Only engines the dialect's own whitelist can render are listed, and each is
#: gated by its ``supports_storage_engine_*`` probe at answer time.
_ENGINE_FACTS = (
    ("InnoDB", True, True, True, True),
    ("Aria", False, False, False, True),
    ("MyISAM", False, False, False, False),
    ("MEMORY", False, False, False, False),
)


class MariaDBStorageEngineSuggestionMixin:
    """Answer core's ``StorageEngineSuggestionSupport`` protocol.

    InnoDB is the only engine on MariaDB that gives an ordinary table
    transactions, row locks and foreign keys together, so it is the answer for
    a table the caller has not otherwise characterised. The engine word is
    passed through this dialect's own validation so the suggestion cannot name
    an engine the formatter refuses.

    Deliberately a plain class, not a subclass of the runtime-checkable
    protocol: that would put a Protocol into the dialect MRO ahead of
    ``SQLDialectBase`` and swallow ``super().__init__()``.
    """

    def _engine_catalogue(self) -> Tuple[StorageEngineProfile, ...]:
        """The recommendable engines on this server, best first.

        Each candidate is gated by the dialect's own per-engine probe, written
        out one branch at a time: the catalogue is a closed list, not a lookup
        by string.
        """
        available = []
        if self.supports_storage_engine_innodb():
            available.append(_ENGINE_FACTS[0])
        if self.supports_storage_engine_aria():
            available.append(_ENGINE_FACTS[1])
        if self.supports_storage_engine_myisam():
            available.append(_ENGINE_FACTS[2])
        if self.supports_storage_engine_memory():
            available.append(_ENGINE_FACTS[3])
        return tuple(
            StorageEngineProfile(
                engine=self.validate_storage_engine_name(engine),
                transactional=transactional,
                foreign_keys=foreign_keys,
                row_locks=row_locks,
                crash_safe=crash_safe,
            )
            for engine, transactional, foreign_keys, row_locks, crash_safe in available
        )

    def suggest_storage_engine(
        self, request: StorageEngineRequest = _DEFAULT_STORAGE_ENGINE_REQUEST
    ) -> StorageEngineSuggestion:
        """Return the first recommendable engine that meets the request."""
        catalogue = self._engine_catalogue()
        selected = next((profile for profile in catalogue if profile.satisfies(request)), None)
        if selected is None:
            return StorageEngineSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=catalogue,
                reason=(
                    "no storage engine this dialect recommends provides every " "requested property"
                ),
                property_reports=suggestion_property_reports(
                    [property_.value for property_ in request.requested], []
                ),
            )
        honoured = []
        for property_ in request.requested:
            if property_ is StorageEngineProperty.TRANSACTIONAL and selected.transactional:
                honoured.append(property_.value)
            elif property_ is StorageEngineProperty.FOREIGN_KEYS and selected.foreign_keys:
                honoured.append(property_.value)
            elif property_ is StorageEngineProperty.ROW_LOCKS and selected.row_locks:
                honoured.append(property_.value)
            elif property_ is StorageEngineProperty.CRASH_SAFE and selected.crash_safe:
                honoured.append(property_.value)
        return StorageEngineSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            selected=selected,
            property_reports=suggestion_property_reports(
                [property_.value for property_ in request.requested], honoured
            ),
        )


__all__ = ["MariaDBStorageEngineSuggestionMixin"]
