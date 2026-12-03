# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/column_type_suggestion.py
"""MariaDB's answer to "which column class does this Python type mean here".

The **column** half of the column-type protocol (the DDL half is
:mod:`.data_type_suggestions`), and it answers a different question from storage.
A column class says what a value can *do*; how it is stored is the DDL layer's
separate decision. That separation is why MariaDB's one famous divergence from
MySQL does not show up in this table at all -- see the ``dict`` entry below.
"""

from typing import Any, Dict, Optional, Type

from rhosocial.activerecord.backend.suggestion.definitions import (
    ColumnTypeSuggestion,
    ExtraColumnTypeSuggestion,
)
from rhosocial.activerecord.backend.expression.column_types import ColumnBase


class MariaDBColumnTypeSuggestionMixin:
    """MariaDB's full framework-committed column-type table, and its narrowing."""

    def suggest_column_types(self) -> ColumnTypeSuggestion:
        """The table in ``mixins.column_type``, with ``dict`` refused below 10.2.

        The one version-dependent entry, and it is a refusal rather than a
        different class:

        * **Below 10.2** MariaDB has no JSON *functions* at all -- neither
          ``JSON_EXTRACT``, ``JSON_VALID`` nor ``JSON_OBJECT``. What it has is
          the ``JSON`` keyword as a plain ``LONGTEXT`` alias, so a value would
          bind and read back as text while every operation a
          :class:`~...column_types.JSONColumn` offers (``json_path``,
          ``json_value``, the key/validity family) failed at the server. That
          is precisely the silent degradation the protocol forbids: a default
          that renders SQL the server rejects, with the error pointing at the
          column rather than at the annotation that asked for it. The honest
          answer is therefore ``None``, which fails at model definition and
          points the author at ``UseColumnType``.

          The boundary is the existing ``JSON_FUNCTIONS`` entry of
          :data:`MARIADB_VERSION_BOUNDARIES` (10.2.3), not a number written
          here, so the gate and the JSON mixin's own ``supports_json_type`` /
          ``supports_json_path`` cannot drift apart. Measured bracket:
          10.6.28 and 13.1.1 both pass the whole JSON family
          (``suggested-pairing-json.md`` table A rows ``mariadb10.6`` /
          ``mariadb13.1``, and §"发现" item 7 lists the gate set). No server
          below 10.2 is wired, so the *low* side of this gate rests on the
          documented 10.2.3 arrival of the functions rather than on a probe --
          which is the same evidence the JSON mixin itself already relies on.

        * **10.2 and above** :class:`~...column_types.JSONColumn`. Note what
          is *not* gated here: neither the ``->`` / ``->>`` operators (native
          only from 13.1, and this backend renders ``JSON_EXTRACT`` instead,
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
        from ..mixins.column_type import MARIADB_COLUMN_TYPES
        from ..mixins.backend import MARIADB_VERSION_BOUNDARIES

        table: Dict[Any, Optional[Type[ColumnBase]]] = dict(MARIADB_COLUMN_TYPES)

        # ``version_at_least``, not a bare ``self.version``: this map is read
        # while a model class is being built, which happens before any
        # connection, and the strict form raises when the dialect has not been
        # adapted. An unadapted dialect answers "not at least 10.2", which is
        # the conservative answer -- ``None`` for ``dict`` -- and adaptation
        # re-asks with the real version.
        if not self.version_at_least(MARIADB_VERSION_BOUNDARIES["JSON_FUNCTIONS"]):
            # No JSON function family exists below 10.2 (see above), so no
            # column class can keep the promise a `dict` value needs: the
            # last-resort `None`, not a class that silently degrades.
            table[dict] = None

        return ColumnTypeSuggestion(table=table)

    def suggest_extra_column_types(self) -> ExtraColumnTypeSuggestion:
        """No backend-owned extra column types."""
        return ExtraColumnTypeSuggestion(table={})


__all__ = ["MariaDBColumnTypeSuggestionMixin"]
