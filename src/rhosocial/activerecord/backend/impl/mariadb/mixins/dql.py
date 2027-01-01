# src/rhosocial/activerecord/backend/impl/mariadb/mixins/dql.py
"""MariaDB DQL (SELECT) capability overrides."""


class MariaDBDQLMixin:
    """MariaDB DQL feature support."""

    def supports_having_without_group_by(self) -> bool:
        """MariaDB allows HAVING without GROUP BY (the whole result is one group)."""
        return True
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_fetch_with_ties(self) -> bool:
        """MariaDB does not support FETCH ... WITH TIES."""
        return False

    def supports_nulls_first_last(self) -> bool:
        """MariaDB does not support explicit NULLS FIRST/LAST ordering."""
        return False

    def default_nulls_order(self, direction):
        """MariaDB treats NULL as the smallest value (ASC -> FIRST, DESC -> LAST)."""
        from rhosocial.activerecord.backend.expression.query_parts.query_parts import NullsOrder, SortDirection

        direction = SortDirection(direction) if isinstance(direction, str) else direction
        return NullsOrder.LAST if direction == SortDirection.DESC else NullsOrder.FIRST


__all__ = ['MariaDBDQLMixin']
