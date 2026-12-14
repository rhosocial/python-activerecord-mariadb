# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/index_suggestion.py
"""MariaDB's index-type suggestion."""

from __future__ import annotations

from rhosocial.activerecord.backend.suggestion.definitions.index_type import (
    IndexTypeProperty,
    IndexTypeRequest,
    IndexTypeSuggestion,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)

#: MariaDB's ``USING`` clause values. ``RTREE`` is the spatial-only third
#: member, reached through ``SPATIAL`` indexes rather than offered here;
#: ``FULLTEXT`` and ``SPATIAL`` are index *kinds*, not ``USING`` values.
MARIADB_INDEX_TYPES = ("BTREE", "HASH")

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_INDEX_TYPE_REQUEST = IndexTypeRequest()


class MariaDBIndexSuggestionMixin:
    """Answer core's ``IndexTypeSuggestionSupport`` protocol.

    MariaDB's ``CREATE INDEX`` grammar carries an ``index_type`` clause spelled
    ``USING {BTREE | HASH}``.

    ``HASH`` is engine-dependent: the MEMORY and NDB engines implement hash
    indexes, while InnoDB -- the engine this dialect recommends for ordinary
    tables -- accepts ``USING HASH`` in its grammar but builds a B-tree under
    it, so the member describes the accepted spelling rather than a promise of
    a hash access path on every engine.

    Deliberately a plain class, not a subclass of the runtime-checkable
    protocol: that would put a Protocol into the dialect MRO ahead of
    ``SQLDialectBase`` and swallow ``super().__init__()``.
    """

    def suggest_index_types(
        self, request: IndexTypeRequest = _DEFAULT_INDEX_TYPE_REQUEST
    ) -> IndexTypeSuggestion:
        """Return the index types MariaDB accepts in ``USING``.

        A preference the dialect has is honoured; one it lacks is refused under
        ``strict`` with the catalogue as the alternatives, and downgraded with
        an ``honoured=False`` report otherwise. A request narrowed to an index
        *kind* (``FULLTEXT`` / ``SPATIAL``) answers absent with the catalogue:
        those kinds have no ``USING`` clause.
        """
        types = MARIADB_INDEX_TYPES
        preferred = request.preferred.upper() if request.preferred is not None else None
        if preferred is not None and preferred in types:
            return IndexTypeSuggestion(
                SuggestionAnswerStatus.SATISFIED,
                SuggestionValueState.VALUED,
                types,
                type=preferred,
                property_reports=self._reports(request, preferred),
            )
        if preferred is not None and request.strict:
            reason = f"MariaDB has no {preferred} index type"
            return IndexTypeSuggestion(
                SuggestionAnswerStatus.REFUSED,
                SuggestionValueState.ABSENT,
                types,
                alternatives=types,
                reason=reason,
                property_reports=self._reports(request, None, reason),
            )
        if request.kind is not None:
            reason = (
                f"{request.kind} indexes take no USING clause; BTREE and HASH "
                "are the USING values of ordinary indexes"
            )
        elif preferred is not None:
            reason = f"{preferred} is unavailable; the dialect keeps its default"
        else:
            reason = ""
        return IndexTypeSuggestion(
            SuggestionAnswerStatus.SATISFIED,
            SuggestionValueState.ABSENT,
            types,
            reason=reason,
            property_reports=self._reports(request, None, reason),
        )

    def _reports(self, request: IndexTypeRequest, chosen, reason: str = ""):
        """One report per requested property, in request order.

        ``types`` is honoured when the catalogue answers the request: always
        without a preference, and with one only when that preference was
        honoured. A downgraded or refused preference leaves it unhonoured with
        the reason, which is what makes the downgrade visible.
        """
        honoured = []
        reasons = {}
        if chosen is not None or request.preferred is None:
            honoured.append(IndexTypeProperty.TYPES.value)
        else:
            reasons[IndexTypeProperty.TYPES.value] = (
                reason or f"MariaDB has no {request.preferred} index type"
            )
        if chosen is not None:
            honoured.append(IndexTypeProperty.USING_CLAUSE.value)
        else:
            reasons[IndexTypeProperty.USING_CLAUSE.value] = (
                reason or "no USING clause is rendered for the default"
            )
        return suggestion_property_reports(
            [property_.value for property_ in request.requested], honoured, reasons
        )


__all__ = ["MARIADB_INDEX_TYPES", "MariaDBIndexSuggestionMixin"]
