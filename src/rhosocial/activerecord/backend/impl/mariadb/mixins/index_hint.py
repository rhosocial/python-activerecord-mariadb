# src/rhosocial/activerecord/backend/impl/mariadb/mixins/index_hint.py
"""Formatting old-style index hints after a MariaDB table reference.

MariaDB accepts ``USE|FORCE|IGNORE INDEX|KEY [FOR {JOIN|ORDER BY|GROUP BY}]
(index_list)`` immediately after a table reference -- after the optional
``PARTITION`` clause and after the alias::

    FROM t PARTITION (p0) AS x USE INDEX FOR JOIN (idx_a) IGNORE KEY FOR
        ORDER BY (PRIMARY)

Every MariaDB release this backend supports has this grammar, so there is
deliberately **no ``supports_*`` switch**: a switch would have exactly one
answer everywhere and would exist only to be always ``True``. The capability
is the formatter's presence, and a dialect without this mixin refuses the node
through :class:`~...expression.bases.bases.BaseExpression`, which reports the
missing formatter by name.

MariaDB 12.1's index-level optimizer hints (``/*+ INDEX(t idx) */``) are a
different construct, written in a comment before the statement rather than
after a table reference; they are a separate phase and are not formatted here.
"""

from typing import Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.impl.mariadb.expression.sources.index_hint import (
        MariaDBIndexHintedRelationRef,
    )

__all__ = ["MariaDBIndexHintMixin"]


class MariaDBIndexHintMixin:
    """Format a hinted table reference by extending the plain reference.

    The name, the ``PARTITION`` clause and the alias are MariaDB's ordinary
    table reference spelling, which :class:`~...dialect.mixins.RelationSourceMixin`
    already formats; the hints are appended after it, so this mixin must be
    composed immediately before that mixin -- its ``super()`` call has to
    resolve to the formatter it extends.
    """

    #: One member, answering one question; there is no group-level gate.
    __capability_gate__ = False

    def format_mariadb_index_hinted_relation(
        self, expr: "MariaDBIndexHintedRelationRef"
    ) -> Tuple[str, tuple]:
        """Format the reference, then its ``index_hint_list``.

        Args:
            expr: The reference being formatted, exposing ``index_hints``.

        Returns:
            A ``(sql, params)`` tuple. The base reference contributes any
            parameters its clause bound (a temporal clause can); hints are
            identifiers, so they bind nothing.
        """
        sql, params = super().format_named_relation(expr)
        fragments = []
        for hint in expr.index_hints:
            names = []
            if hint.primary_key:
                # PRIMARY is a keyword in this position and is never quoted;
                # an index literally named "PRIMARY" is a different thing.
                names.append("PRIMARY")
            names.extend(self.format_identifier(name) for name in hint.indexes)
            names_sql = ", ".join(names)
            fragments.append(f"{hint.action.value} INDEX FOR {hint.scope.value} ({names_sql})")
        return f"{sql} {' '.join(fragments)}", params
