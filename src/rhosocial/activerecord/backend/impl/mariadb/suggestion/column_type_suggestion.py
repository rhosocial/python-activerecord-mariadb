# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/column_type_suggestion.py
"""MariaDB's answer to "which column class does this Python type mean here".

The **column** half of the column-type protocol (the DDL half is
:mod:`.data_type_suggestion`), and it answers a different question from storage.
A column class says what a value can *do*; how it is stored is the DDL layer's
separate decision.

Every framework key gets an entry. An entry is either valued with a column class
or refused with a typed fallback and a reason -- a bare ``None`` is no longer a
legal answer, so the ``dict`` refusal below 10.2 names what the caller can do
instead (supply a declaration, carry the value as text, or upgrade).
"""

from __future__ import annotations

from rhosocial.activerecord.backend.suggestion.definitions.column_types import (
    ColumnTypeEntry,
    ColumnTypeRequest,
    ColumnTypeSuggestion,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    TypeFallback,
    type_property_reports,
)

from .specific_column_type_suggestion import MariaDBSpecificColumnTypeSuggestionMixin

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_COLUMN_TYPE_REQUEST = ColumnTypeRequest()


class MariaDBColumnTypeSuggestionMixin(MariaDBSpecificColumnTypeSuggestionMixin):
    """MariaDB's full framework-committed column-type table, and its narrowing."""

    def suggest_column_types(
        self, request: ColumnTypeRequest = _DEFAULT_COLUMN_TYPE_REQUEST
    ) -> ColumnTypeSuggestion:
        """The table in ``mixins.column_type``, with ``dict`` refused below 10.2.

        The one version-dependent entry, and it is a refusal rather than a
        different class:

        * **Below 10.2** MariaDB has no JSON *functions* at all -- neither
          ``JSON_EXTRACT``, ``JSON_VALID`` nor ``JSON_OBJECT``. What it has is
          the ``JSON`` keyword as a plain ``LONGTEXT`` alias, so a value would
          bind and read back as text while every operation a
          :class:`~...column_types.JSONColumn` offers (``json_path``,
          ``json_value``, the key/validity family) failed at the server. That
          is precisely the silent degradation the protocol forbids. The honest
          answer is a refusal with alternatives, which fails at model
          definition and points the author at ``UseColumnType``.

          The boundary is the existing ``JSON_FUNCTIONS`` entry of
          :data:`MARIADB_VERSION_BOUNDARIES` (10.2.3), not a number written
          here, so the gate and the JSON mixin's own ``supports_json_type`` /
          ``supports_json_path`` cannot drift apart.

        * **10.2 and above** :class:`~...column_types.JSONColumn`. Note what
          is *not* gated here: neither the ``->`` / ``->>`` operators (native
          only from 13.1, and this backend formats ``JSON_EXTRACT`` instead,
          which works on every version) nor ``JSON_EQUALS`` (13.1+). Those are
          *operation* facts, owned by the JSON mixin's own capability probes,
          where a caller can ask about one operation instead of losing the
          whole column class over it.

        The containers (``list`` / ``tuple`` / ``set`` / ``frozenset``) keep
        their :class:`~...column_types.JSONColumn` answer below 10.2 as well.
        The 10.2 gate exists because the JSON function family is what
        ``JSONColumn`` offers; an array of primitives carried as JSON text
        still has length and containment to lose, and refusing five entries to
        protect one would be a wider refusal than the measurement supports.
        """
        # The table stays on the old mixin for one migration cycle so its
        # existing import path keeps working; import it lazily to avoid a cycle.
        from ..mixins.backend import MARIADB_VERSION_BOUNDARIES
        from ..mixins.column_type import MARIADB_COLUMN_TYPES

        entries = {}
        for python_type, column_class in MARIADB_COLUMN_TYPES.items():
            if column_class is None:
                entries[python_type] = ColumnTypeEntry.refused(
                    (TypeFallback.SUPPLY_DECLARATION, TypeFallback.TEXT_CARRIER),
                    "MariaDB has no column class for this annotation; supply "
                    "one with UseColumnType",
                )
            else:
                entries[python_type] = ColumnTypeEntry.valued(column_class)

        # ``version_at_least``, not a bare ``self.version``: this map is read
        # while a model class is being created, which happens before any
        # connection, and the strict form raises when the dialect has not been
        # adapted. An unadapted dialect answers "not at least 10.2", which is
        # the conservative answer -- a refusal for ``dict`` -- and adaptation
        # re-asks with the real version.
        if not self.version_at_least(MARIADB_VERSION_BOUNDARIES["JSON_FUNCTIONS"]):
            # No JSON function family exists below 10.2 (see above), so no
            # column class can keep the promise a `dict` value needs.
            entries[dict] = ColumnTypeEntry.refused(
                (
                    TypeFallback.SUPPLY_DECLARATION,
                    TypeFallback.TEXT_CARRIER,
                    TypeFallback.NEWER_VERSION,
                ),
                "MariaDB below 10.2 has no JSON function family, so JSONColumn "
                "would silently degrade; supply a column type with "
                "UseColumnType, carry the value as text, or upgrade to 10.2.3+",
            )

        reports = type_property_reports(request.requested, request.requested)
        return ColumnTypeSuggestion.from_table(entries, request, reports)


__all__ = ["MariaDBColumnTypeSuggestionMixin"]
