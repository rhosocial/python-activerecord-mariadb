# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/substitute_type_suggestion.py
"""MariaDB's substitute-type table: core concepts the server spells otherwise."""

from rhosocial.activerecord.backend.suggestion.definitions.data_types import (
    SubstituteTypeEntry,
    SubstituteTypeRequest,
    SubstituteTypeSuggestion,
    substitute_type_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    type_property_reports,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_SUBSTITUTE_TYPE_REQUEST = SubstituteTypeRequest()


class MariaDBSubstituteTypeSuggestionMixin:
    """The mapping half of MariaDB's type-substitution answer."""

    def suggest_substitute_types(
        self, request: SubstituteTypeRequest = _DEFAULT_SUBSTITUTE_TYPE_REQUEST
    ) -> SubstituteTypeSuggestion:
        """What MariaDB stores for each core concept it cannot spell.

        A concept MariaDB genuinely has is **rendered**, not suggested -- the
        native ``ENUM`` is the obvious one: it used to appear here as
        ``MariaDBEnumType``, which said "I cannot render this" from a dialect
        that renders ``ENUM(...)`` perfectly well, and a name in both sets is
        one of the two being a lie.

        What is left is the honest remainder:

        ``uuid``
            **Version-dependent, because MariaDB's answer changed.** Native
            ``UUID`` arrived in **10.7**, so from there the concept is
            *rendered* (see ``format_data_type_mariadb_uuid``). Before it there
            is no UUID type at all: a UUID is stored as a 16-byte ``BINARY``,
            and the substitute names that class.

        ``real``
            MariaDB documents ``REAL`` as one of the three words for the 8-byte
            type, but the catalog never writes the word back: a ``REAL`` column
            reports ``COLUMN_TYPE = 'double'`` (or ``'float'`` under the
            ``REAL_AS_FLOAT`` SQL mode), so the declared ``RealType`` cannot
            round-trip. The substitute is ``DoubleType`` -- the storage the
            default server builds -- and ``FloatType`` is what to declare when
            4-byte single precision is what was meant.

        ``binary`` / ``varbinary``
            The converse of the core ``blob`` case, which MariaDB *renders*: a
            ``BLOB`` here is unbounded, so it cannot stand in for a
            width-constrained ``BINARY(n)`` or ``VARBINARY(n)``. The
            substitutes are therefore the backend's own width-carrying classes
            rather than ``MariaDBBinaryType`` for both, which would silently
            drop the ``n`` that is the whole point of ``varbinary``.

        ``array``
            SQL:2016 defines arrays as a *constructed type* over every data
            type, and MariaDB implements none of them -- a column cannot be
            declared ``INT[]``. What MariaDB does have is a native ``JSON``
            column that validates its contents, and that is what this backend's
            own array support raises on every array operation it cannot do
            ("Use JSON arrays instead"). So the substitute is ``JsonType``.

        ``xml``
            **Version-dependent, because MariaDB's answer changed.** MariaDB
            had no XML type at all before **12.3**; on such a server an XML
            document is text with no validation applied to it, which is what
            ``TextType`` says. From 12.3 MariaDB has a native ``XMLTYPE``
            column type, and substituting ``TEXT`` there would be simply
            wrong: the substitute becomes
            :class:`~...expression.types.MariaDBXmlType`.

        ``interval``
            ``INTERVAL`` on MariaDB is an **expression** keyword -- ``INTERVAL 1
            DAY`` inside ``DATE_ADD`` -- and never a column type, so a span has
            to be stored as something else. ``TIME`` caps at about 34 days and
            has no months or years, an integer has no unit, so what is left is
            the character form MariaDB's own interval arithmetic produces --
            ``1 02:03:04.000000`` -- which is why the suggestion is
            ``VarCharType``: it is a suggestion, not a promise.
        """
        # Imported here rather than at module scope: the version table lives on
        # the backend mixin and importing it eagerly would close an import cycle
        # with the old mixin module during the migration window.
        from rhosocial.activerecord.backend.expression.types import (
            DoubleType,
            JsonType,
            TextType,
            VarCharType,
        )

        from ..expression.types import (
            MariaDBBinaryType,
            MariaDBVarBinaryType,
            MariaDBXmlType,
        )
        from ..mixins.backend import MARIADB_VERSION_BOUNDARIES

        # MariaDB 12.3 added the native ``XMLTYPE`` column type, and before it
        # there was no XML type at all; naming either unconditionally would be
        # wrong on the other side of the boundary. The key stays ``xml`` either
        # way, so a caller asking "what does this backend do with XML?" gets an
        # answer on every server, and the class it names is one this dialect can
        # actually render.
        xml_substitute = (
            MariaDBXmlType if self.version >= MARIADB_VERSION_BOUNDARIES["XMLTYPE"] else TextType
        )

        substitutes = {
            "binary": MariaDBBinaryType,
            "varbinary": MariaDBVarBinaryType,
            "real": DoubleType,
            "array": JsonType,
            "xml": xml_substitute,
            "interval": VarCharType,
        }
        # Before 10.7 there is no native UUID: name the 16-byte BINARY that
        # actually stores it. From 10.7 on the renderer owns the concept and a
        # substitute here would be a second, contradictory answer.
        if self.version < MARIADB_VERSION_BOUNDARIES["UUID"]:
            substitutes["uuid"] = MariaDBBinaryType
        mapping = {
            concept: SubstituteTypeEntry.for_concept(concept, substitute)
            for concept, substitute in substitutes.items()
        }
        reports = type_property_reports(request.requested, request.requested)
        return substitute_type_answer(mapping, request, reports)


__all__ = ["MariaDBSubstituteTypeSuggestionMixin"]
