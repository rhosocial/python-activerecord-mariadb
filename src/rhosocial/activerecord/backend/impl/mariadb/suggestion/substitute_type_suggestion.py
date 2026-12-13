# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/substitute_type_suggestion.py
"""MariaDB's substitute-type table: core concepts the server spells otherwise."""

from rhosocial.activerecord.backend.suggestion.definitions import SubstituteTypeSuggestion


class MariaDBSubstituteTypeSuggestionMixin:
    """The mapping half of MariaDB's type-substitution answer."""

    def suggest_substitute_types(self) -> SubstituteTypeSuggestion:
        """What MariaDB stores for each core concept it cannot spell.

        A concept MariaDB genuinely has is **rendered**, not suggested — the
        native ``ENUM`` is the obvious one: it used to appear here as
        ``MariaDBEnumType``, which said "I cannot render this" from a dialect
        that renders ``ENUM(...)`` perfectly well, and a name in both sets is
        one of the two being a lie.

        What is left is the honest remainder. ``real`` joins it for the reason its
        entry gives:

        ``uuid``
            **Version-dependent, because MariaDB's answer changed.** Native
            ``UUID`` arrived in **10.7**, so from there the concept is
            *rendered* (see ``format_data_type_mariadb_uuid``). Before it there
            is no UUID type at all: a UUID is stored as a 16-byte ``BINARY``,
            and the substitute names that class. Leaving the key out on an
            older server would make the concept neither rendered nor
            substituted -- D9's "silence is not an answer" -- so the entry
            follows the server exactly the way ``xml`` does below.

        ``real``
            MariaDB documents ``REAL`` as one of the three words for the 8-byte
            type — its DOUBLE page gives ``DOUBLE``, ``DOUBLE PRECISION`` and
            ``REAL`` one grammar and says "``REAL`` and ``DOUBLE PRECISION`` are
            synonyms, unless the ``REAL_AS_FLOAT`` SQL mode is enabled, in which
            case ``REAL`` is a synonym for FLOAT rather than DOUBLE". Measured
            on all fifteen wired servers, 10.2.44 through 13.1.1, which agree
            byte for byte: a ``REAL`` column reports ``COLUMN_TYPE = 'double'``
            (and ``REAL UNSIGNED`` reports ``'double unsigned'``), while under
            ``REAL_AS_FLOAT`` it reports ``'float'``. The catalog therefore
            never writes the word ``real`` back, so the concept cannot
            round-trip: a declared ``RealType`` would introspect as a
            ``DoubleType`` on a default server and as a ``FloatType`` under the
            mode. The substitute is ``DoubleType`` — the storage the default
            server builds — and ``FloatType`` is what to declare when 4-byte
            single precision is what was meant. :meth:`suggest_substitute_advice`
            carries that sentence into the caller's error.

        ``binary`` / ``varbinary``
            The converse of the core ``blob`` case, which MariaDB *renders*: a
            ``BLOB`` here is unbounded, so it cannot stand in for a
            width-constrained ``BINARY(n)`` or ``VARBINARY(n)``. The
            substitutes are therefore the backend's own width-carrying classes
            rather than ``MariaDBBinaryType`` for both, which would silently
            drop the ``n`` that is the whole point of ``varbinary``.

        ``array``
            SQL:2016 defines arrays as a *constructed type* over every data
            type, and MariaDB implements none of them — a column cannot be
            declared ``INT[]``. What MariaDB does have is a native ``JSON``
            column that validates its contents, and that is what this backend's
            own array support raises on every array operation it cannot do
            ("Use JSON arrays instead"). So the substitute is ``JsonType``,
            which is what a MariaDB array is actually made of.

        ``xml``
            **Version-dependent, because MariaDB's answer changed.**
            MariaDB had no XML type at all before **12.3**: not a native one,
            not an alias, no ``XML`` keyword in its DDL grammar, and
            ``CREATE TABLE t (c XML)`` fails with errno 4161. On such a server an
            XML document is text with no validation applied to it, which is what
            ``TextType`` says — an accurate description of the storage rather
            than a consolation prize.

            From **12.3** MariaDB has a native ``XMLTYPE`` column type, and
            substituting ``TEXT`` there would be simply wrong: the backend can
            store a real XML column. The substitute becomes
            :class:`~...expression.types.MariaDBXmlType` — "basic XML storage
            capabilities only, without validation or specialized XML-specific
            functionality", 4 GB maximum "same as ``LONGBLOB``", no length
            permitted — which is a genuinely different column from ``TEXT``, so
            the suggestion has to follow the server rather than stay fixed.
            (PostgreSQL, which has ``XML`` natively *and* validates it against a
            registered schema, is why the two backends differ here and neither is
            wrong.)

        ``interval``
            The one suggestion with no exact answer, so the reasoning is worth
            stating. ``INTERVAL`` on MariaDB is an **expression** keyword —
            ``INTERVAL 1 DAY`` inside ``DATE_ADD`` — and never a column type,
            so there is nothing for an interval *column* to be. A span has to be
            stored as something else, and the two candidates are both lossy:
            ``TIME`` holds at most 838:59:59 (about 34 days) and has no notion
            of months or years at all, while an integer has no unit. What is
            left is the character form MariaDB's own interval arithmetic
            produces — ``1 02:03:04.000000`` — which is why the suggestion is
            ``VarCharType``: bounded, and readable by a human debugging a row.
            It is a suggestion, not a promise, and the caller is free to store
            seconds in a ``BIGINT`` instead.
        """
        # Imported here rather than at module scope: the version table lives on
        # the backend mixin and importing it eagerly would close an import cycle
        # with the old mixin module during the migration window.
        from ..mixins.backend import MARIADB_VERSION_BOUNDARIES
        from ..expression.types import (
            MariaDBBinaryType,
            MariaDBVarBinaryType,
            MariaDBXmlType,
        )
        from rhosocial.activerecord.backend.expression.types import (
            DoubleType,
            JsonType,
            TextType,
            VarCharType,
        )

        # The one version-dependent entry. MariaDB 12.3 added the native
        # ``XMLTYPE`` column type, and before it there was no XML type at all;
        # naming ``TextType`` unconditionally would be wrong on every 12.3+ server
        # (the backend *can* store an XML column there) and naming
        # ``MariaDBXmlType`` unconditionally would point a 12.2 or 11.x caller at
        # a type whose formatter refuses to render. The key stays ``xml`` either
        # way, so a caller asking "what does this backend do with XML?" gets an
        # answer on every server, and the class it names is one this dialect can
        # actually render — the property ``verify_backend.py`` checks.
        xml_substitute = (
            MariaDBXmlType
            if self.version >= MARIADB_VERSION_BOUNDARIES["XMLTYPE"]
            else TextType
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
        return SubstituteTypeSuggestion(mapping=substitutes)


__all__ = ["MariaDBSubstituteTypeSuggestionMixin"]
