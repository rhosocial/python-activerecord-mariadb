# src/rhosocial/activerecord/backend/impl/mariadb/protocols/index_hint.py
"""MariaDB old-style index-hint protocol."""

from typing import TYPE_CHECKING, Protocol, Tuple, runtime_checkable

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.impl.mariadb.expression.sources.index_hint import (
        MariaDBIndexHintedRelationRef,
    )


@runtime_checkable
class MariaDBIndexHintSupport(Protocol):
    """MariaDB old-style index hints, attached to a table reference.

    Grammar: ``tbl_name [[AS] alias] [index_hint_list]``, where each hint is
    ``USE|FORCE|IGNORE {INDEX|KEY} [FOR {JOIN|ORDER BY|GROUP BY}]
    (index_list)``.

    Official Documentation:
    - https://mariadb.com/docs/server/ha-and-performance/optimization-and-tuning/query-optimizations/use-index

    The same page states the fact this node is shaped around: "The default is
    'FOR JOIN', which means that the hint only affects how the WHERE clause is
    optimized" -- so a hint without ``FOR`` is not an all-scopes hint here.

    Version Requirements:
    - None. Every MariaDB release this backend supports accepts these forms.

    No capability switch is declared on purpose: a ``supports_*`` answer would
    be ``True`` on every supported version, so it would say nothing a caller
    could act on. The capability is the formatter's presence, and a dialect
    without it refuses the node by naming the missing formatter.

    MariaDB 12.1's index-level optimizer hints (``/*+ INDEX(t idx) */``) are a
    separate construct and a separate phase; this protocol is not about them.
    """

    def format_mariadb_index_hinted_relation(self, expr: "MariaDBIndexHintedRelationRef") -> Tuple[str, tuple]:
        """Format a table reference followed by its old-style index hints.

        Args:
            expr: A ``MariaDBIndexHintedRelationRef``, the reference whose
                hints are being formatted.

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        ...
