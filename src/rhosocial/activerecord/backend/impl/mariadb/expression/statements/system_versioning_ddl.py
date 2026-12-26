# src/rhosocial/activerecord/backend/impl/mariadb/expression/statements/system_versioning_ddl.py
"""MariaDB ALTER TABLE system-versioning toggle statement.

MariaDB can add or drop system versioning on an existing table:

    ALTER TABLE t ADD SYSTEM VERSIONING;
    ALTER TABLE t DROP SYSTEM VERSIONING;

This is a migration-relevant DDL action specific to MariaDB.
"""

from typing import Optional, TYPE_CHECKING

from rhosocial.activerecord.backend.expression.bases.bases import BaseExpression

if TYPE_CHECKING:  # pragma: no cover
    from ...dialect import MariaDBDialect

__all__ = ["MariaDBAlterTableSystemVersioningStatement"]


class MariaDBAlterTableSystemVersioningStatement(BaseExpression):
    """``ALTER TABLE <table> ADD|DROP SYSTEM VERSIONING``.

    Args:
        dialect: The MariaDB dialect, or ``None`` for a later binding.
        table: Target table name.
        enable: ``True`` to ADD, ``False`` to DROP system versioning.
        schema: Optional database name.
    """

    def __init__(
        self,
        dialect: Optional["MariaDBDialect"],
        table: str,
        *,
        enable: bool,
        schema: Optional[str] = None,
    ):
        super().__init__(dialect)
        self.table = table
        self.enable = bool(enable)
        self.schema = schema

    @property
    def format_method(self) -> str:
        return "format_mariadb_alter_table_system_versioning_statement"
