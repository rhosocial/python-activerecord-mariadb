# src/rhosocial/activerecord/backend/impl/mariadb/mixins/system_versioning.py
"""MariaDB System-Versioned Tables mixin.

MariaDB 10.3+ supports system-versioned tables for temporal data tracking.
This is a MariaDB-specific feature not available in MySQL.
"""
from datetime import date, datetime, time
from typing import Any, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.expression.bases import BaseExpression

from .backend import MARIADB_VERSION_BOUNDARIES

if TYPE_CHECKING:
    pass


def _render_timestamp_argument(expr: Any, params: list) -> str:
    """Render one timestamp argument as SQL, collecting its parameters.

    An expression renders itself; a date/time value is quoted in its ISO
    form; anything else is quoted as text, exactly as the grammar expects.
    """
    if isinstance(expr, BaseExpression):
        sql, bound = expr.to_sql()
        params.extend(bound)
        return sql
    if isinstance(expr, (datetime, date, time)):
        expr = expr.isoformat()
    return f"'{expr}'"


class MariaDBSystemVersioningMixin:
    """MariaDB System-Versioned Tables support mixin.

    MariaDB 10.3+ supports system-versioned tables that automatically
    keep historical versions of rows.

    Features:
    - WITH SYSTEM VERSIONING: Create versioned table
    - FOR SYSTEM_TIME AS OF: Query historical data at a point in time
    - FOR SYSTEM_TIME BETWEEN: Query data between timestamps
    - FOR SYSTEM_TIME FROM...TO: Query data in a range
    - FOR SYSTEM_TIME ALL: Query all historical data
    - WITHOUT SYSTEM VERSIONING: Query current data only

    Official Documentation:
    - https://mariadb.com/kb/en/system-versioned-tables/

    Version Requirements:
    - MariaDB 10.3+

    Example:
        CREATE TABLE users (
            id INT PRIMARY KEY,
            name VARCHAR(100)
        ) WITH SYSTEM VERSIONING;

        SELECT * FROM users FOR SYSTEM_TIME AS OF TIMESTAMP '2024-01-01 00:00:00';
    """
    # One master switch gates the whole group; the validator reads it.
    __capability_gate__ = True

    def supports_system_versioning(self) -> bool:
        """Whether system-versioned tables are supported.

        MariaDB 10.3+ supports system-versioned tables.

        Returns:
            True if MariaDB version >= 10.3.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['SYSTEM_VERSIONING'])

    def validate_system_versioning_gate(self) -> bool:
        """Gate for the ``system_versioning`` group, read from its master switch."""
        return self.supports_system_versioning()

    def supports_temporal_tables(self) -> bool:
        """Whether temporal tables are supported.

        This is an alias for supports_system_versioning() to match
        the generic protocol.

        Returns:
            True if MariaDB version >= 10.3.0.
        """
        return self.supports_system_versioning()

    def render_for_system_time_as_of(
        self,
        expr: Any
    ) -> Tuple[str, tuple]:
        """Format FOR SYSTEM_TIME AS OF clause.

        Queries the table as it was at the specified timestamp.

        Args:
            timestamp: Point in time to query. Can be:
                - datetime object
                - timestamp string
                - expression

        Returns:
            Tuple of (SQL string, parameters tuple).

        Example:
            >>> dialect.render_for_system_time_as_of('2024-01-01 00:00:00')
            ("FOR SYSTEM_TIME AS OF '2024-01-01 00:00:00'", ())
        """
        if not self.supports_system_versioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
            raise UnsupportedFeatureError(
                self.name,
                "FOR SYSTEM_TIME AS OF",
                "System-versioned tables require MariaDB 10.3 or later."
            )

        if isinstance(expr, BaseExpression):
            ts_sql, ts_params = expr.to_sql()
            return f"FOR SYSTEM_TIME AS OF {ts_sql}", ts_params

        if isinstance(expr, (datetime, date, time)):
            expr = expr.isoformat()

        return f"FOR SYSTEM_TIME AS OF '{expr}'", ()

    def _format_for_system_time_between_parts(
        self,
        start: Any,
        end: Any
    ) -> Tuple[str, tuple]:
        """Format FOR SYSTEM_TIME BETWEEN clause.

        Queries rows that were visible at any point between two timestamps.

        Args:
            start: Start timestamp.
            end: End timestamp.

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        if not self.supports_system_versioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
            raise UnsupportedFeatureError(
                self.name,
                "FOR SYSTEM_TIME BETWEEN",
                "System-versioned tables require MariaDB 10.3 or later."
            )

        all_params = []

        def _render_ts(expr):
            return _render_timestamp_argument(expr, all_params)

        start_sql = _render_ts(start)
        end_sql = _render_ts(end)

        return f"FOR SYSTEM_TIME BETWEEN {start_sql} AND {end_sql}", tuple(all_params)

    def _format_for_system_time_from_to_parts(
        self,
        start: Any,
        end: Any
    ) -> Tuple[str, tuple]:
        """Format FOR SYSTEM_TIME FROM...TO clause.

        Queries rows that were visible during a time range, but not at
        the exact boundaries.

        Args:
            start: Start timestamp (exclusive).
            end: End timestamp (exclusive).

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        if not self.supports_system_versioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
            raise UnsupportedFeatureError(
                self.name,
                "FOR SYSTEM_TIME FROM...TO",
                "System-versioned tables require MariaDB 10.3 or later."
            )

        all_params = []

        def _render_ts(expr):
            return _render_timestamp_argument(expr, all_params)

        start_sql = _render_ts(start)
        end_sql = _render_ts(end)

        return f"FOR SYSTEM_TIME FROM {start_sql} TO {end_sql}", tuple(all_params)

    def render_for_system_time_all(self) -> Tuple[str, tuple]:
        """Format FOR SYSTEM_TIME ALL clause.

        Queries all historical rows including current and deleted rows.

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        if not self.supports_system_versioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
            raise UnsupportedFeatureError(
                self.name,
                "FOR SYSTEM_TIME ALL",
                "System-versioned tables require MariaDB 10.3 or later."
            )

        return "FOR SYSTEM_TIME ALL", ()

    def render_without_system_versioning(self) -> Tuple[str, tuple]:
        """Format WITHOUT SYSTEM VERSIONING clause.

        Queries only current data, excluding historical rows.

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        return "WITHOUT SYSTEM VERSIONING", ()


__all__ = ['MariaDBSystemVersioningMixin']
