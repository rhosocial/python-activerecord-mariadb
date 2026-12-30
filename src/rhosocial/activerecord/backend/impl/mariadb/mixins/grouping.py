# src/rhosocial/activerecord/backend/impl/mariadb/mixins/grouping.py
"""MariaDB advanced grouping support mixin."""

from typing import TYPE_CHECKING, Tuple

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.query_parts.query_parts import (
        GroupingClause,
    )


class MariaDBGroupingMixin:
    """MariaDB ROLLUP/GROUPING SETS support."""
    # Each member answers its own question; there is no group-level gate.
    __capability_gate__ = False

    def supports_rollup(self) -> bool:
        """MariaDB supports ROLLUP with GROUP BY."""
        return True

    def supports_cube(self) -> bool:
        """MariaDB's ``GROUP BY`` has no ``CUBE`` form."""
        return False

    def supports_grouping_sets(self) -> bool:
        """MariaDB's ``GROUP BY`` has no ``GROUPING SETS`` form."""
        return False

    def format_grouping_clause(self, expr: "GroupingClause") -> Tuple[str, tuple]:
        """Format the grouping clause through the shared formatter.

        Declared here so every member of the group resolves to this backend;
        the spelling is core's, which already refuses CUBE and GROUPING SETS
        through the probes above.
        """
        return super().format_grouping_clause(expr)


__all__ = ['MariaDBGroupingMixin']
