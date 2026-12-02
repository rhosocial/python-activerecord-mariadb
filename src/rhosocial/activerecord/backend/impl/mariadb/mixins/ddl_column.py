# src/rhosocial/activerecord/backend/impl/mariadb/mixins/ddl_column.py
"""MariaDB DDL column mixins: one module for the column domain.

The column actions MariaDB spells beyond the standard -- MODIFY COLUMN,
CHANGE COLUMN and the IF [NOT] EXISTS qualifiers on ADD / DROP COLUMN -- are
members of the one domain, so they share this module: a capability group is
named by its module, and ``ddl_column`` is the name this domain answers to.
"""
from typing import Tuple


class MariaDBDDLColumnMixin:
    """MariaDB DDL column and table capability checks.

    ``format_identity_clause`` is deliberately **not** overridden here. The
    old override rewrote every ``IdentityClause`` to `` AUTO_INCREMENT`` and
    dropped the generation mode and the start/increment options; MariaDB
    refuses the standard clause (see ``MariaDBGeneratedColumnMixin``), so the
    core formatter's fail-closed refusal is the correct answer, and
    ``AutoIncrementClause`` is the node that renders `` AUTO_INCREMENT``.
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_if_not_exists_table(self) -> bool:
        return True

    def supports_if_exists_table(self) -> bool:
        return True

    def supports_rename_table(self) -> bool:
        return True

    def supports_rename_column(self) -> bool:
        """Whether ``ALTER TABLE ... RENAME COLUMN`` is supported.

        RENAME COLUMN entered MariaDB in 10.5.2. Older servers rename a
        column by restating its definition under the new name with ``CHANGE
        COLUMN``, which this backend renders through ``ChangeColumnAction``.

        Gated rather than answered True, because the unconditional default
        would have a pre-10.5.2 server receive a statement its grammar does
        not have.
        """
        return self.version_at_least((10, 5, 2))

    def supports_table_partitioning(self) -> bool:
        return True

    def supports_index_if_exists(self) -> bool:
        return True

    def supports_index_if_not_exists(self) -> bool:
        return True

    def supports_functional_index(self) -> bool:
        return True

    def supports_index_type(self) -> bool:
        return True

    def supports_fulltext_index(self) -> bool:
        return True

    def supports_fulltext_parser(self) -> bool:
        return True

    def supports_fulltext_query_expansion(self) -> bool:
        return True


__all__ = [
    'MariaDBDDLColumnMixin',
    'MariaDBModifyColumnMixin',
    'MariaDBAlterColumnModifierMixin',
]


class MariaDBModifyColumnMixin:
    """MariaDB MODIFY COLUMN and CHANGE COLUMN implementation.

    MariaDB ALTER TABLE features beyond SQL standard:
    - MODIFY COLUMN: Redefine a column with new specification (name unchanged)
    - CHANGE COLUMN: Rename and redefine a column in one operation
    - FIRST/AFTER: Column positioning within the table

    Version Requirements:
    - MODIFY COLUMN: All MariaDB versions
    - CHANGE COLUMN: All MariaDB versions
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_modify_column(self) -> bool:
        """Whether MODIFY COLUMN is supported (all MariaDB versions)."""
        return True

    def supports_change_column(self) -> bool:
        """Whether CHANGE COLUMN is supported (all MariaDB versions)."""
        return True

    def format_modify_column_action(self, expr) -> Tuple[str, tuple]:
        """Format MODIFY COLUMN action for ALTER TABLE.

        Args:
            action: ModifyColumn action instance

        Returns:
            Tuple of (SQL string, parameters tuple)
        """
        col_sql, col_params = self.format_column_definition(expr.column)
        sql = f"MODIFY COLUMN {col_sql}"
        if expr.after_column:
            sql += f" AFTER {self.format_identifier(expr.after_column)}"
        elif expr.first:
            sql += " FIRST"
        return sql, col_params

    def format_change_column_action(self, expr) -> Tuple[str, tuple]:
        """Format CHANGE COLUMN action for ALTER TABLE.

        Args:
            action: ChangeColumn action instance

        Returns:
            Tuple of (SQL string, parameters tuple)
        """
        col_sql, col_params = self.format_column_definition(expr.column)
        sql = f"CHANGE COLUMN {self.format_identifier(expr.old_name)} {col_sql}"
        if expr.after_column:
            sql += f" AFTER {self.format_identifier(expr.after_column)}"
        elif expr.first:
            sql += " FIRST"
        return sql, col_params


__all__ = ['MariaDBModifyColumnMixin']


class MariaDBAlterColumnModifierMixin:
    """MariaDB column qualifiers for ALTER TABLE actions.

    MariaDB supports the ``IF NOT EXISTS`` / ``IF EXISTS`` qualifiers on
    ``ADD COLUMN`` and ``DROP COLUMN`` since 10.0.2 (vendor extensions,
    not in ISO/IEC 9075-2 §11.10). Applications opt in via
    ``if_not_exists`` / ``if_exists``; ``None`` (default) renders the plain
    SQL-standard form.
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_add_column_if_not_exists(self) -> bool:
        """``ADD COLUMN IF NOT EXISTS`` is supported since MariaDB 10.0.2."""
        return True

    def supports_drop_column_if_exists(self) -> bool:
        """``DROP COLUMN IF EXISTS`` is supported since MariaDB 10.0.2."""
        return True

    def format_add_column_action(self, expr) -> Tuple[str, tuple]:
        column_sql, column_params = self.format_column_definition(expr.column)
        if getattr(expr, "if_not_exists", None) is True:
            return f"ADD COLUMN IF NOT EXISTS {column_sql}", column_params
        return f"ADD COLUMN {column_sql}", column_params

    def format_drop_column_action(self, expr) -> Tuple[str, tuple]:
        if getattr(expr, "if_exists", None) is True:
            return f"DROP COLUMN IF EXISTS {self.format_identifier(expr.column_name)}", ()
        return f"DROP COLUMN {self.format_identifier(expr.column_name)}", ()
