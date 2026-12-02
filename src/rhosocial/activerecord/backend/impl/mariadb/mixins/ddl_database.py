# src/rhosocial/activerecord/backend/impl/mariadb/mixins/ddl_database.py
"""MariaDB database DDL mixin."""
from __future__ import annotations

from typing import Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.statements import (
        AlterDatabaseStatement,
        CreateDatabaseStatement,
        DropDatabaseStatement,
    )


class MariaDBDatabaseMixin:
    """MariaDB database DDL support.

    MariaDB's CREATE SCHEMA is synonymous with CREATE DATABASE.
    MariaDB additionally supports OR REPLACE and RENAME.
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_database(self) -> bool:
        return True

    def supports_create_database(self) -> bool:
        return True

    def supports_drop_database(self) -> bool:
        return True

    def supports_alter_database(self) -> bool:
        return True

    # One-check validator mirroring core's AlterDatabaseMixin: returns True or
    # raises the same UnsupportedFeatureError as core.

    def validate_alter_database_supported(self, expr: "AlterDatabaseStatement") -> bool:
        """One check: ALTER DATABASE is supported. Returns True or raises."""
        if not self.supports_alter_database():
            raise UnsupportedFeatureError(
                self.name, "ALTER DATABASE",
                f"{self.name} does not support ALTER DATABASE."
            )
        return True

    def supports_database_if_not_exists(self) -> bool:
        return True

    def supports_database_if_exists(self) -> bool:
        return True

    def supports_database_encoding(self) -> bool:
        """MariaDB supports CHARACTER SET."""
        return True

    def supports_database_collation(self) -> bool:
        """MariaDB supports COLLATE."""
        return True

    def supports_database_or_replace(self) -> bool:
        """MariaDB supports CREATE OR REPLACE DATABASE."""
        return True

    def format_create_database_statement(
        self, expr: CreateDatabaseStatement
    ) -> Tuple[str, tuple]:
        from rhosocial.activerecord.backend.expression.objects import Database

        if not isinstance(expr.database, Database):
            raise TypeError(
                f"CreateDatabaseStatement.database must be a Database, "
                f"got {type(expr.database).__name__}"
            )
        parts = ["CREATE"]
        if expr.or_replace:
            parts.append("OR REPLACE")
        parts.append("DATABASE")
        if expr.if_not_exists:
            parts.append("IF NOT EXISTS")
        parts.append(expr.database.to_sql()[0])
        if expr.encoding:
            parts.append(f"CHARACTER SET {expr.encoding}")
        if expr.collation:
            parts.append(f"COLLATE {expr.collation}")
        return " ".join(parts), ()

    def format_drop_database_statement(
        self, expr: DropDatabaseStatement
    ) -> Tuple[str, tuple]:
        from rhosocial.activerecord.backend.expression.objects import Database

        if not isinstance(expr.database, Database):
            raise TypeError(
                f"DropDatabaseStatement.database must be a Database, "
                f"got {type(expr.database).__name__}"
            )
        parts = ["DROP DATABASE"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        parts.append(expr.database.to_sql()[0])
        return " ".join(parts), ()

    def format_alter_database_statement(
        self, expr: AlterDatabaseStatement
    ) -> Tuple[str, tuple]:
        from rhosocial.activerecord.backend.expression.objects import Database
        from rhosocial.activerecord.backend.expression.statements import AlterDatabaseAction

        if not isinstance(expr.database, Database):
            raise TypeError(
                f"AlterDatabaseStatement.database must be a Database, "
                f"got {type(expr.database).__name__}"
            )
        parts = ["ALTER DATABASE"]
        parts.append(expr.database.to_sql()[0])
        if expr.action == AlterDatabaseAction.RENAME_TO:
            parts.append(f"RENAME TO {self.format_identifier(expr.target)}")
        elif expr.action == AlterDatabaseAction.CHARACTER_SET:
            parts.append(f"CHARACTER SET {expr.target}")
        elif expr.action == AlterDatabaseAction.COLLATION:
            parts.append(f"COLLATE {expr.target}")
        return " ".join(parts), ()


__all__ = ['MariaDBDatabaseMixin']
