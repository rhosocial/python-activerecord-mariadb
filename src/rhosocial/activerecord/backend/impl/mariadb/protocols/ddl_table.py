# src/rhosocial/activerecord/backend/impl/mariadb/protocols/ddl_table.py
"""MariaDB table DDL protocols: one module for the table domain.

The table statement forms MariaDB spells beyond the standard -- CREATE
TABLE options, RENAME TABLE and the statement-level ALTER TABLE
qualifiers -- are members of the one domain, so they share this module: a
capability group is named by its module, and ``ddl_table`` is the name this
domain answers to.
"""

from typing import Protocol, Tuple, TYPE_CHECKING, runtime_checkable

from rhosocial.activerecord.backend.dialect.protocols import TableObjectSupport

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.statements.ddl_table import (
        ColumnDefinition,
        CreateTableStatement,
        IndexDefinition,
        TableConstraint,
    )
    from rhosocial.activerecord.backend.expression.statements import (
        ColumnConstraint,
        ColumnPrimaryKeyConstraint,
        CreateTableLikeStatement,
        ReferencesClause,
        TableForeignKeyConstraint,
    )
    from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
        MariaDBRenameIndexStatement,
        MariaDBRenameTableStatement,
    )


@runtime_checkable
class MariaDBTableSupport(TableObjectSupport, Protocol):
    """MariaDB table DDL protocol.

    Feature Source: Native support (no extension required)

    MariaDB table features beyond SQL standard:
    - ENGINE storage engine selection
    - CHARSET/COLLATE character set options
    - AUTO_INCREMENT column attribute
    - Inline index definitions in CREATE TABLE
    - Table-level COMMENT
    - CREATE TABLE ... LIKE syntax
    - Row format options
    - CREATE OR REPLACE TABLE (MariaDB 10.1+)
    - WITH SYSTEM VERSIONING (MariaDB 10.3+)

    Official Documentation:
    - CREATE TABLE: https://mariadb.com/kb/en/create-table/
    - CREATE TABLE ... LIKE: https://mariadb.com/kb/en/create-table-like/

    Version Requirements:
    - Basic features: All versions
    - Various storage engines: All versions
    - CREATE OR REPLACE TABLE: MariaDB 10.1+
    - System-versioned tables: MariaDB 10.3+
    """

    def format_references_clause(self, expr: "ReferencesClause") -> Tuple[str, tuple]:
        """Format ``REFERENCES`` with MariaDB's spaced column list.

        Core spells the column list unspaced; this override is the one place
        the backend's ``SHOW CREATE TABLE``-compatible spelling is produced.
        """
        ...  # pragma: no cover

    def supports_create_table_as_bind_parameters(self) -> bool:
        """Whether this statement's body may carry bind parameters.

        Defaults to ``False``: a DDL statement carries no bind parameters
        unless the dialect says it can, so a dialect that does not answer
        refuses rather than emitting a statement the engine may reject. A
        dialect whose engine accepts them returns ``True``.
        """
        ...  # pragma: no cover

    def supports_create_table_like(self) -> bool:
        """Whether CREATE TABLE ... LIKE is supported.

        MariaDB supports copying table structure with LIKE syntax.
        """
        ...

    def supports_storage_engine_option(self) -> bool:
        """Whether ENGINE option is supported.

        MariaDB supports multiple storage engines (InnoDB, MyISAM, Aria, etc.).
        """
        ...

    def supports_charset_option(self) -> bool:
        """Whether CHARSET/COLLATE options are supported.

        MariaDB supports character set and collation at table level.
        """
        ...

    def supports_create_or_replace_table(self) -> bool:
        """Whether CREATE OR REPLACE TABLE is supported (MariaDB 10.1+)."""
        ...

    def format_create_table_statement(self, expr: "CreateTableStatement") -> Tuple[str, tuple]:
        """Format CREATE TABLE statement.

        Note: core's ``CreateTableSupport`` declares this interface too.
        MariaDB-specific table options (``engine`` / ``charset`` /
        ``collate``) are typed fields on ``MariaDBCreateTableOptions``,
        not a ``dialect_options`` bag.
        """
        ...

    def supports_inline_index(self) -> bool:
        """Whether an index may be declared inside CREATE TABLE (MariaDB: yes)."""
        ...

    def supports_table_comment(self) -> bool:
        """Whether a table-level COMMENT may be given (MariaDB: yes)."""
        ...

    def format_create_table_like_statement(
        self, expr: "CreateTableLikeStatement"
    ) -> Tuple[str, tuple]:
        """Format CREATE TABLE ... LIKE statement."""
        ...

    def format_column_definition(self, expr: "ColumnDefinition") -> Tuple[str, tuple]:
        """Format a column definition (name, type, constraints, comment)."""
        ...

    def supports_column_comment(self) -> bool:
        """Whether an inline column COMMENT is supported (MariaDB: yes)."""
        ...

    def format_table_constraint(self, expr: "TableConstraint") -> Tuple[str, tuple]:
        """Format a table-level constraint (PRIMARY KEY / UNIQUE / FOREIGN KEY)."""
        ...

    def format_column_constraint(self, expr: "ColumnConstraint") -> Tuple[str, tuple]:
        """Format a column-level constraint, refusing the name and the
        enforcement trait on every branch but the column-level foreign key."""
        ...

    def format_column_primary_key_constraint(
        self, expr: "ColumnPrimaryKeyConstraint"
    ) -> Tuple[str, tuple]:
        """Format the column-level ``PRIMARY KEY`` branch with MariaDB's ``AUTO_INCREMENT``."""
        ...

    def format_table_foreign_key_constraint(
        self, expr: "TableForeignKeyConstraint"
    ) -> Tuple[str, tuple]:
        """Format a table-level ``FOREIGN KEY`` with MariaDB's spaced column list."""
        ...

    def format_index_definition(self, expr: "IndexDefinition") -> Tuple[str, tuple]:
        """Format an inline index definition inside CREATE TABLE."""
        ...


@runtime_checkable
class MariaDBRenameTableSupport(Protocol):
    """MariaDB RENAME TABLE support protocol.

    Feature Source: Native support (all versions)

    MariaDB supports atomic multi-table renames in a single statement:

        RENAME TABLE[S] [IF EXISTS] tbl_name [WAIT n | NOWAIT]
          TO new_tbl_name [, tbl_name2 TO new_tbl_name2] ...

    Official Documentation:
    - RENAME TABLE: https://mariadb.com/kb/en/rename-table/

    Version Requirements:
    - Basic multi-table rename: All versions
    - WAIT n | NOWAIT: MariaDB 10.3+
    - Statement-level IF EXISTS: MariaDB 10.5+
    """

    def supports_rename_table(self) -> bool:
        """Whether RENAME TABLE is supported."""
        ...

    def supports_multi_table_rename(self) -> bool:
        """Whether multiple rename pairs in one statement are supported."""
        ...

    def supports_rename_table_if_exists(self) -> bool:
        """Whether statement-level IF EXISTS is supported (MariaDB 10.5+)."""
        ...

    def supports_rename_table_wait(self) -> bool:
        """Whether WAIT n | NOWAIT lock wait option is supported (MariaDB 10.3+)."""
        ...

    def format_rename_table_statement(
        self,
        expr: "MariaDBRenameTableStatement",
    ) -> Tuple[str, tuple]:
        """Format a MariaDB RENAME TABLE statement.

        Args:
            expr: MariaDBRenameTableStatement with typed fields:
                ``if_exists`` (MariaDB 10.5+), ``wait`` / ``nowait``
                (MariaDB 10.3+).
        """
        ...


@runtime_checkable
class MariaDBAlterTableSupport(Protocol):
    """MariaDB ALTER TABLE statement-level support protocol.

    Feature Source: Native support (version-dependent)

    MariaDB extends the ALTER TABLE header with:
    - Statement-level ``IF EXISTS`` (MariaDB 10.5+): no error if the table
      does not exist
    - ``WAIT n | NOWAIT`` metadata lock wait timeout (MariaDB 10.3+)
    - ``RENAME INDEX`` (MariaDB 10.5.3+): rename an index in-place

    Official Documentation:
    - ALTER TABLE: https://mariadb.com/kb/en/alter-table/
    - WAIT and NOWAIT: https://mariadb.com/kb/en/wait-and-nowait/

    Version Requirements:
    - Statement-level IF EXISTS: MariaDB 10.5+
    - WAIT n | NOWAIT: MariaDB 10.3+
    - RENAME INDEX: MariaDB 10.5.3+
    """

    def supports_alter_table_if_exists(self) -> bool:
        """Whether statement-level ALTER TABLE IF EXISTS is supported (10.5+)."""
        ...

    def supports_alter_table_wait(self) -> bool:
        """Whether ALTER TABLE WAIT n | NOWAIT is supported (10.3+)."""
        ...

    def supports_rename_index(self) -> bool:
        """Whether ALTER TABLE ... RENAME INDEX is supported (10.5.3+)."""
        ...

    def format_rename_index_statement(
        self,
        expr: "MariaDBRenameIndexStatement",
    ) -> Tuple[str, tuple]:
        """Format a MariaDB ALTER TABLE ... RENAME INDEX statement."""
        ...
