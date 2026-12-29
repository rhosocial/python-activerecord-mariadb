# src/rhosocial/activerecord/backend/impl/mariadb/mixins/dml.py
"""MariaDB DML operations mixin.

MariaDB-specific DML operations including INSERT IGNORE, REPLACE INTO,
LOAD DATA INFILE, and RETURNING clause support.
"""
from typing import Any, List, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from .backend import MARIADB_VERSION_BOUNDARIES

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.statements import (
        InsertStatement,
    )
    from ..expression.statements.load_data import MariaDBLoadDataStatement


def _escape_infile_path(value: str) -> str:
    """Escape a declared LOAD DATA file-path atom before concatenation."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


class MariaDBDMLOperationMixin:
    """MariaDB-specific DML operations mixin.

    MariaDB DML features beyond SQL standard:
    - INSERT IGNORE: Silently ignore rows that would cause errors
    - REPLACE INTO: Delete and re-insert on duplicate key
    - LOAD DATA INFILE: High-performance bulk data import
    - RETURNING clause: Return data from affected rows (per statement)

    Version Requirements:
    - INSERT IGNORE: All MariaDB versions
    - REPLACE INTO: All MariaDB versions
    - LOAD DATA INFILE: All MariaDB versions
    - DELETE ... RETURNING: MariaDB 10.2+
    - INSERT / REPLACE ... RETURNING: MariaDB 10.5+
    - UPDATE ... RETURNING: MariaDB 13.0+
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_insert_ignore(self) -> bool:
        """Whether INSERT IGNORE is supported.

        MariaDB supports INSERT IGNORE in all versions.

        Returns:
            True.
        """
        return True

    def supports_replace_into(self) -> bool:
        """Whether REPLACE INTO is supported.

        MariaDB supports REPLACE INTO in all versions.

        Returns:
            True.
        """
        return True

    def supports_load_data(self) -> bool:
        """Whether LOAD DATA INFILE is supported.

        MariaDB supports LOAD DATA INFILE in all versions.

        Returns:
            True.
        """
        return True

    def supports_returning_for_insert(self) -> bool:
        """Whether RETURNING is supported for INSERT.

        MariaDB 10.5+ supports RETURNING for INSERT.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING'])

    def supports_returning_for_delete(self) -> bool:
        """Whether RETURNING is supported for DELETE.

        ``DELETE ... RETURNING`` was measured accepted from 10.2, three
        release lines before INSERT grew the clause.

        Returns:
            True if MariaDB version >= 10.2.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING_DELETE'])

    def supports_returning_for_replace(self) -> bool:
        """Whether RETURNING is supported for REPLACE.

        MariaDB 10.5+ supports RETURNING for REPLACE.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING'])

    def supports_returning_for_update(self) -> bool:
        """Whether RETURNING is supported for UPDATE.

        MariaDB 13.0+ supports RETURNING for single-table UPDATE.

        Returns:
            True if MariaDB version >= 13.0.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RETURNING_UPDATE'])

    def format_insert_statement(
        self,
        expr: "InsertStatement"
    ) -> Tuple[str, tuple]:
        """Format INSERT statement with MariaDB-specific options.

        Extends the base implementation to support:
        - INSERT IGNORE via MariaDBInsertExpression(ignore=True)
        - REPLACE INTO via MariaDBInsertExpression(replace=True)
        - RETURNING clause (10.5+)

        Args:
            expr: InsertStatement instance.

        Returns:
            Tuple of (SQL string, parameters tuple).

        Raises:
            TypeError: ``expr.into`` is not a Table. It carries its own
                format_method, so an Index would render as a well-formed
                INSERT over that index's name.
            ValueError: If both 'ignore' and 'replace' are specified,
                       or if 'replace' is used with 'on_conflict'.
        """
        from rhosocial.activerecord.backend.expression.objects import Table

        if not isinstance(expr.into, Table):
            raise TypeError(
                f"InsertStatement.into must be a Table, "
                f"got {type(expr.into).__name__}"
            )
        if self.strict_validation:
            expr.validate(strict=True)

        # ``replace`` / ``ignore`` are MariaDB node fields: the core
        # ``InsertStatement`` declares neither, so which modifiers exist is a
        # question about the class and is answered with isinstance rather
        # than probed off the instance.
        from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
            MariaDBInsertExpression,
        )

        if isinstance(expr, MariaDBInsertExpression):
            is_replace = expr.replace
            is_ignore = expr.ignore
        else:
            is_replace = False
            is_ignore = False

        if is_replace and is_ignore:
            raise ValueError("Cannot use both 'replace' and 'ignore' options together")

        if is_replace and expr.on_conflict:
            raise ValueError("REPLACE INTO does not support ON CONFLICT clause")

        all_params: List[Any] = []
        table_sql, table_params = expr.into.to_sql()
        all_params.extend(table_params)

        if is_replace:
            parts = ["REPLACE INTO"]
        else:
            parts = ["INSERT"]
            if is_ignore:
                parts.append("IGNORE")
            parts.append("INTO")
        parts.append(table_sql)

        columns_sql = ""
        if expr.columns:
            columns_sql = "(" + ", ".join([self.format_identifier(c) for c in expr.columns]) + ")"
            parts.append(columns_sql)

        from rhosocial.activerecord.backend.expression.statements import (
            DefaultValuesSource, ValuesSource, SelectSource
        )

        if isinstance(expr.source, DefaultValuesSource):
            parts.append("DEFAULT VALUES")
        elif isinstance(expr.source, ValuesSource):
            # The VALUES branch is the base's, delegated rather than
            # re-implemented: core has collected the "expression versus bare
            # host value" judgement in format_insert_values_source, so a bare
            # scalar cell binds behind a placeholder here too instead of
            # crashing on a missing to_sql.
            values_sql, values_params = self.format_insert_values_source(expr.source)
            parts.append(values_sql)
            all_params.extend(values_params)
        elif isinstance(expr.source, SelectSource):
            s_sql, s_params = expr.source.select_query.to_sql()
            parts.append(s_sql)
            all_params.extend(s_params)

        sql = ' '.join(parts)

        if expr.on_conflict:
            conflict_sql, conflict_params = self.format_on_conflict_clauses(expr)
            sql += f" {conflict_sql}"
            all_params.extend(conflict_params)

        if expr.returning:
            if not self.supports_returning_for_insert():
                from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
                raise UnsupportedFeatureError(
                    self.name,
                    "RETURNING clause",
                    "RETURNING clause for INSERT requires MariaDB 10.5 or later."
                )
            returning_sql, returning_params = self.render_returning_clause_from_obj(expr.returning)
            sql += f" {returning_sql}"
            all_params.extend(returning_params)

        return sql, tuple(all_params)

    def format_on_conflict_clause(self, expr: Any) -> Tuple[str, tuple]:
        """Format ON DUPLICATE KEY UPDATE clause (MariaDB upsert).

        Every part of the clause is validated before any spelling: this dialect
        cannot name a conflict target, has no DO NOTHING form, and has no WHERE
        on the update branch. A clause with no assignment is refused instead of
        being rendered as the former ``id = id`` no-op UPDATE.

        Args:
            expr: OnConflictClause instance.

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        from rhosocial.activerecord.backend.expression.bases import BaseExpression

        self.validate_upsert_gate(expr)
        self.validate_on_conflict_target(expr)
        self.validate_on_conflict_constraint(expr)
        self.validate_on_conflict_target_where(expr)
        self.validate_on_conflict_do_nothing(expr)
        self.validate_on_conflict_do_update(expr)
        self.validate_on_conflict_update_where(expr)

        if not expr.update_assignments:
            raise UnsupportedFeatureError(
                self.name,
                "ON DUPLICATE KEY UPDATE without assignments",
                "MariaDB has no DO NOTHING form; the clause must assign at least "
                "one column with the proposed value.",
            )

        all_params = []
        parts = ["ON DUPLICATE KEY UPDATE"]

        update_parts = []
        for col_name, value_expr in expr.update_assignments.items():
            col_sql = self.format_identifier(col_name)
            # The clause's contract declares ``BaseExpression`` values, so
            # the kind is asserted rather than sniffed: a host value that
            # used to be silently ``str()``-ed into the SQL text now
            # fails here instead of rendering as SQL it was never
            # checked against.
            if not isinstance(value_expr, BaseExpression):
                raise TypeError(
                    f"update_assignments[{col_name!r}] must be a "
                    f"BaseExpression, got {type(value_expr).__name__}"
                )
            val_sql, val_params = value_expr.to_sql()
            all_params.extend(val_params)
            update_parts.append(f"{col_sql} = {val_sql}")

        parts.append(" ".join(update_parts))

        return " ".join(parts), tuple(all_params)

    def format_proposed_value(self, expr: Any) -> Tuple[str, tuple]:
        """Spell the value the INSERT proposes for a column.

        MariaDB names no ``excluded`` pseudo-relation: the incoming row's value
        is read through ``VALUES(col)``, and the column is quoted by this
        dialect like any other identifier. No parameter is bound -- the column
        name is part of the text, not a value.

        Args:
            expr: ProposedValue instance naming ``column``.

        Returns:
            Tuple of the ``VALUES(<quoted column>)`` spelling and an empty
            parameters tuple.
        """
        self.validate_upsert_gate(expr)
        return f"VALUES({self.format_identifier(expr.column)})", ()

    def format_load_data_statement(self, expr: "MariaDBLoadDataStatement") -> Tuple[str, tuple]:
        """Format LOAD DATA INFILE statement.

        Args:
            expr: LoadDataExpression instance.

        Returns:
            Tuple of (SQL string, parameters tuple).

        Raises:
            TypeError: ``expr.table`` is not a Table. LOAD DATA writes rows
                into a relation, so an Index here would render as a well-formed
                statement over that index's name.
        """
        from rhosocial.activerecord.backend.expression.objects import Table

        if not isinstance(expr.table, Table):
            raise TypeError(
                f"MariaDBLoadDataStatement.table must be a Table, "
                f"got {type(expr.table).__name__}"
            )
        expr.validate(strict=self.strict_validation)

        parts = ["LOAD DATA"]

        if expr.options.local:
            parts.append("LOCAL")

        parts.append("INFILE")

        file_path_escaped = _escape_infile_path(expr.file_path)
        parts.append(f"'{file_path_escaped}'")

        if expr.options.replace:
            parts.append("REPLACE")
        elif expr.options.ignore:
            parts.append("IGNORE")

        parts.append("INTO TABLE")
        # LOAD DATA writes into a relation, and MariaDB can load into a table in
        # another database. The target is therefore a schema object whose
        # catalog slot says which one; as a bare identifier it could not.
        table_sql, table_params = expr.table.to_sql()
        parts.append(table_sql)
        all_params = list(table_params)

        if expr.options.character_set:
            parts.append(f"CHARACTER SET {expr.options.character_set}")

        field_parts = []
        if expr.options.fields_terminated_by is not None:
            field_parts.append(f"TERMINATED BY '{expr.options.fields_terminated_by}'")
        if expr.options.fields_enclosed_by is not None:
            field_parts.append(f"ENCLOSED BY '{expr.options.fields_enclosed_by}'")
        if expr.options.fields_escaped_by is not None:
            field_parts.append(f"ESCAPED BY '{expr.options.fields_escaped_by}'")
        if field_parts:
            parts.append("FIELDS " + " ".join(field_parts))

        line_parts = []
        if expr.options.lines_terminated_by is not None:
            line_parts.append(f"TERMINATED BY '{expr.options.lines_terminated_by}'")
        if expr.options.lines_starting_by is not None:
            line_parts.append(f"STARTING BY '{expr.options.lines_starting_by}'")
        if line_parts:
            parts.append("LINES " + " ".join(line_parts))

        if expr.options.ignore_lines:
            parts.append(f"IGNORE {expr.options.ignore_lines} LINES")

        if expr.options.column_list:
            cols = ", ".join(self.format_identifier(c) for c in expr.options.column_list)
            parts.append(f"({cols})")

        if expr.options.set_assignments:
            set_parts = []
            for col, val in expr.options.set_assignments.items():
                set_parts.append(f"{self.format_identifier(col)} = {val}")
            parts.append("SET " + ", ".join(set_parts))

        return ' '.join(parts), tuple(all_params)

    def render_replace_statement(self, expr: "InsertStatement") -> Tuple[str, tuple]:
        """Format REPLACE INTO statement.

        REPLACE INTO is a MariaDB/MySQL extension that either:
        - Inserts a new row if the primary key doesn't exist
        - Deletes the existing row and inserts a new one if the primary key exists

        Note: AUTO_INCREMENT value changes on replacement.

        Args:
            expr: ReplaceExpression instance (similar to InsertStatement).

        Returns:
            Tuple of (SQL string, parameters tuple).

        Raises:
            TypeError: ``expr.into`` is not a Table.
        """
        from rhosocial.activerecord.backend.expression.objects import Table

        if not isinstance(expr.into, Table):
            raise TypeError(
                f"InsertStatement.into must be a Table, "
                f"got {type(expr.into).__name__}"
            )
        all_params: List[Any] = []
        table_sql, table_params = expr.into.to_sql()
        all_params.extend(table_params)

        parts = ["REPLACE INTO", table_sql]

        columns_sql = ""
        if expr.columns:
            columns_sql = "(" + ", ".join([self.format_identifier(c) for c in expr.columns]) + ")"
            parts.append(columns_sql)

        from rhosocial.activerecord.backend.expression.statements import (
            DefaultValuesSource, ValuesSource, SelectSource
        )

        if isinstance(expr.source, DefaultValuesSource):
            parts.append("DEFAULT VALUES")
        elif isinstance(expr.source, ValuesSource):
            # The VALUES branch is the base's, delegated rather than
            # re-implemented: core has collected the "expression versus bare
            # host value" judgement in format_insert_values_source, so a bare
            # scalar cell binds behind a placeholder here too instead of
            # crashing on a missing to_sql.
            values_sql, values_params = self.format_insert_values_source(expr.source)
            parts.append(values_sql)
            all_params.extend(values_params)
        elif isinstance(expr.source, SelectSource):
            s_sql, s_params = expr.source.select_query.to_sql()
            parts.append(s_sql)
            all_params.extend(s_params)

        sql = ' '.join(parts)

        if expr.returning:
            if not self.supports_returning_for_replace():
                from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
                raise UnsupportedFeatureError(
                    self.name,
                    "RETURNING clause",
                    "RETURNING clause for REPLACE requires MariaDB 10.5 or later."
                )
            returning_sql, returning_params = self.render_returning_clause_from_obj(expr.returning)
            sql += f" {returning_sql}"
            all_params.extend(returning_params)

        return sql, tuple(all_params)


__all__ = ['MariaDBDMLOperationMixin']
