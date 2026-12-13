# src/rhosocial/activerecord/backend/impl/mariadb/mixins/returning.py
"""MariaDB RETURNING clause mixin.

MariaDB supports RETURNING for DELETE from 10.2, and for INSERT/REPLACE from
10.5. This is a MariaDB-specific feature not available in MySQL.
"""
from typing import Tuple, TYPE_CHECKING

from .backend import MARIADB_VERSION_BOUNDARIES

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.statements import ReturningClause


class MariaDBReturningMixin:
    """MariaDB RETURNING clause support mixin.

    MariaDB supports RETURNING for DELETE from 10.2, and for INSERT/REPLACE
    from 10.5, returning data from affected rows.

    Features:
    - RETURNING *: Return all columns
    - RETURNING col1, col2: Return specific columns
    - RETURNING expr AS alias: Return expressions with aliases

    Official Documentation:
    - https://mariadb.com/kb/en/insert-on-duplicate/
    - https://mariadb.com/kb/en/delete/
    - https://mariadb.com/kb/en/replace/

    Version Requirements:
    - DELETE: MariaDB 10.2.0+
    - INSERT / REPLACE: MariaDB 10.5.0+
    - UPDATE: MariaDB 13.0.0+

    Comparison with PostgreSQL:
    - PostgreSQL supports RETURNING for INSERT, UPDATE, DELETE, MERGE
    - MariaDB supports RETURNING for INSERT, DELETE, REPLACE; UPDATE from 13.0
    - MariaDB supports RETURNING with ON DUPLICATE KEY UPDATE

    Example:
        INSERT INTO users (name) VALUES ('John') RETURNING id, name;
        DELETE FROM users WHERE id = 1 RETURNING *;
        REPLACE INTO users (id, name) VALUES (1, 'Jane') RETURNING id;
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_returning(self) -> bool:
        """Whether RETURNING clause is supported.

        MariaDB 10.5+ supports RETURNING.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING'])

    def supports_returning_expression(self) -> bool:
        """Whether expressions are supported in RETURNING.

        MariaDB 10.5+ supports expressions and aliases in RETURNING.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING'])

    def supports_returning_for_insert(self) -> bool:
        """Whether RETURNING is supported for INSERT.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING'])

    def supports_returning_for_delete(self) -> bool:
        """Whether RETURNING is supported for DELETE.

        ``DELETE ... RETURNING`` predates ``INSERT ... RETURNING``: it was
        measured accepted from 10.2.44, so the DELETE gate must not reuse the
        INSERT key.

        Returns:
            True if MariaDB version >= 10.2.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING_DELETE'])

    def supports_returning_for_replace(self) -> bool:
        """Whether RETURNING is supported for REPLACE.

        Note: REPLACE is a MariaDB/MySQL-specific statement that
        DELETEs and INSERTs on duplicate key.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING'])

    def supports_returning_for_update(self) -> bool:
        """Whether RETURNING is supported for UPDATE.

        MariaDB 13.0 added ``UPDATE ... RETURNING`` (MDEV-5092). It accepts
        expressions and the ``OLD_VALUE()`` function, so pre- and post-update
        values can be read in a single round trip.

        Only **single-table** UPDATE is supported; MariaDB rejects the clause
        on a multi-table UPDATE.

        Returns:
            True if MariaDB version >= 13.0.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING_UPDATE'])

    # Protocol aliases (without _for_) expected by ReturningSupport
    def supports_returning_insert(self) -> bool:
        """Whether RETURNING clause is supported for INSERT."""
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING'])

    def supports_returning_delete(self) -> bool:
        """Whether RETURNING clause is supported for DELETE (10.2+)."""
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING_DELETE'])

    def supports_returning_update(self) -> bool:
        """Whether RETURNING clause is supported for UPDATE.

        The core ``format_update_statement`` consults this alias (not the
        ``_for_`` variant), so both must agree or the clause is rejected
        regardless of what ``supports_returning_for_update`` reports.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING_UPDATE'])


    def render_returning_clause_from_obj(
        self,
        expr: "ReturningClause"
    ) -> Tuple[str, tuple]:
        """Format RETURNING clause from ReturningClause object.

        Args:
            expr: ReturningClause instance with expressions.

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        if not self.supports_returning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
            raise UnsupportedFeatureError(
                self.name,
                "RETURNING clause",
                "RETURNING clause requires MariaDB 10.5 or later. "
                "Use a separate SELECT statement to retrieve the affected data."
            )

        all_params = []
        expr_parts = []

        for item in expr.expressions:
            expr_sql, expr_params = item.to_sql()
            expr_parts.append(expr_sql)
            all_params.extend(expr_params)

        returning_sql = f"RETURNING {', '.join(expr_parts)}"

        if expr.alias:
            returning_sql += f" AS {self.format_identifier(expr.alias)}"

        return returning_sql, tuple(all_params)


__all__ = ['MariaDBReturningMixin']
