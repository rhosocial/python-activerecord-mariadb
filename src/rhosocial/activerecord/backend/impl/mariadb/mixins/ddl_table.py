# src/rhosocial/activerecord/backend/impl/mariadb/mixins/ddl_table.py
"""MariaDB table DDL mixins: one module for the table domain.

The table statement forms MariaDB spells beyond the standard -- CREATE TABLE
options, RENAME TABLE and the statement-level ALTER TABLE qualifiers -- are
members of the one domain, so they share this module: a capability group is
named by its module, and ``ddl_table`` is the name this domain answers to.

MariaDB-specific features:
- ENGINE storage engine selection
- CHARSET/COLLATE character set options
- AUTO_INCREMENT column attribute
- Inline index definitions in CREATE TABLE
- Table-level COMMENT
- CREATE TABLE ... LIKE syntax
- RENAME TABLE with statement-level IF EXISTS and WAIT / NOWAIT
- ALTER TABLE with statement-level IF EXISTS, WAIT / NOWAIT and RENAME INDEX
"""
from typing import Any, Dict, List, Tuple, TYPE_CHECKING

from .backend import MARIADB_VERSION_BOUNDARIES
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.statements.ddl_table import (
        ColumnConstraint,
        ColumnPrimaryKeyConstraint,
        CreateTableLikeStatement,
        CreateTableStatement,
    )
    from rhosocial.activerecord.backend.expression.statements import (
        AlterTableStatement,
        ColumnDefinition,
        IndexDefinition,
        ReferencesClause,
        TableConstraint,
        TableForeignKeyConstraint,
    )
    from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
        MariaDBRenameIndexStatement,
        MariaDBRenameTableStatement,
    )


class MariaDBTableMixin:
    """MariaDB table DDL implementation.

    MariaDB-specific features:
    - ENGINE storage engine selection
    - CHARSET/COLLATE character set options
    - AUTO_INCREMENT column attribute
    - Inline index definitions in CREATE TABLE
    - Table-level COMMENT
    - CREATE TABLE ... LIKE syntax
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_create_table_like(self) -> bool:
        """MariaDB supports CREATE TABLE ... LIKE syntax."""
        return True


    def supports_create_table_as_bind_parameters(self) -> bool:
        """MariaDB accepts bind parameters in a CTAS body.

        Measured on 13.1rc: ``CREATE TABLE t AS SELECT %s FROM s`` is
        accepted and the table is created. MariaDB's "parameters" are
        interpolated client-side, so the value is baked into the text.
        """
        return True
    def format_create_table_like_statement(self, expr: "CreateTableLikeStatement") -> Tuple[str, tuple]:
        """Format CREATE TABLE ... LIKE by delegating to the generic formatter.

        MariaDB uses the generic vendor form
        ``CREATE [TEMPORARY] TABLE [IF NOT EXISTS] <t> LIKE <src>`` provided by
        the core ``TableMixin``; this override only forwards to it so that the
        MariaDB-specific mixin satisfies the protocol it advertises.

        No object-kind check here, and that is deliberate rather than an
        oversight: the check belongs to the formatter that reads the slots, and
        this one is core's. Delegating keeps it.
        """
        return super().format_create_table_like_statement(expr)

    def supports_inline_index(self) -> bool:
        """MariaDB allows inline INDEX/KEY definitions."""
        return True

    def supports_table_comment(self) -> bool:
        """Whether inline ``COMMENT 'text'`` on ``CREATE TABLE`` is supported.

        MariaDB formats the table comment as an inline table option (and the
        column comment inside the column definition), so both capabilities
        advertise True and the inline path is the formatting path.
        """
        return True

    def supports_column_comment(self) -> bool:
        """Whether inline ``COMMENT 'text'`` in a column definition is
        supported. MariaDB formats it natively."""
        return True

    def supports_storage_engine_option(self) -> bool:
        """MariaDB supports multiple storage engines."""
        return True

    def supports_charset_option(self) -> bool:
        """MariaDB supports CHARSET/COLLATE at table level."""
        return True

    def supports_create_or_replace_table(self) -> bool:
        """Whether CREATE OR REPLACE TABLE is supported.

        MariaDB 10.1+ supports CREATE OR REPLACE TABLE.

        Returns:
            True if MariaDB version >= 10.1.0.
        """
        return self.version_at_least((10, 1, 0))

    def format_create_table_statement(self, expr: "CreateTableStatement") -> Tuple[str, tuple]:
        """Format CREATE TABLE statement for MariaDB.

        Handles MariaDB-specific syntax including:
        - Inline index definitions
        - Storage options (ENGINE, CHARSET, COLLATE)
        - Table-level comments
        - AUTO_INCREMENT in column definitions
        - Partition clause

        Raises:
            TypeError: ``expr.table`` is not a Table. A view would be formatted as a
                well-formed CREATE TABLE over that view's name.
            UnsupportedFeatureError: If the dialect does not support a
                MariaDB-refused option.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
        from rhosocial.activerecord.backend.expression.objects import Table

        if not isinstance(expr.table, Table):
            raise TypeError(
                f"CreateTableStatement.table must be a Table, "
                f"got {type(expr.table).__name__}"
            )
        if expr.tablespace:
            raise UnsupportedFeatureError(
                self.name, "TABLESPACE",
                "MariaDB does not support table tablespaces.",
            )
        if expr.inherits:
            raise UnsupportedFeatureError(
                self.name, "table INHERITS",
                "MariaDB does not support table inheritance.",
            )
        all_params: List[Any] = []

        options_part = ""
        # ``table_options`` is a declared field of the core statement (the
        # ``CreateTableOptions`` header modifiers), so it is read by name;
        # ``None`` is its declared default, not a probe fallback.
        table_options = expr.table_options
        if table_options is not None:
            options_sql, options_params = table_options.to_sql()
            if options_sql:
                options_part = options_sql
            all_params.extend(options_params)
        parts = ["CREATE"]
        if options_part:
            parts.append(options_part)
        if expr.temporary:
            parts.append("TEMPORARY")
        parts.append("TABLE")
        if expr.if_not_exists:
            parts.append("IF NOT EXISTS")
        # ``expr.table`` is the row-source reference the core statement
        # already created; it formats through the dialect's qualified-name
        # path, so a schema-qualified CREATE TABLE keeps its database
        # instead of being flattened to a bare name here.
        table_sql, table_params = expr.table.to_sql()
        parts.append(table_sql)
        all_params.extend(table_params)

        column_parts = []
        for col_def in expr.columns:
            col_sql, col_params = self.format_column_definition(col_def)
            column_parts.append(col_sql)
            all_params.extend(col_params)

        for t_const in expr.table_constraints:
            const_sql, const_params = self.format_table_constraint(t_const)
            column_parts.append(const_sql)
            all_params.extend(const_params)

        for idx_def in expr.indexes:
            idx_sql, idx_params = self.format_index_definition(idx_def)
            column_parts.append(idx_sql)
            all_params.extend(idx_params)

        parts.append(f"({', '.join(column_parts)})")

        if expr.storage_options:
            storage_sql = self._format_storage_options(expr.storage_options)
            if storage_sql:
                parts.append(storage_sql)

        from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
            MariaDBCreateTableOptions,
        )
        # The second read is the same declared field as above: the comment is
        # part of the generic ``CreateTableOptions`` contract, so both reads
        # are by name rather than probes.
        table_options = expr.table_options
        if table_options is not None and table_options.comment is not None:
            comment_sql, _ = self.format_table_comment_clause(table_options.comment)
            parts.append(comment_sql.strip())

        if isinstance(table_options, MariaDBCreateTableOptions):
            if table_options.engine:
                parts.append(f"ENGINE={self.inline_sql_literal(table_options.engine)}")
            if table_options.charset:
                parts.append(f"DEFAULT CHARSET={self.inline_sql_literal(table_options.charset)}")
            if table_options.collate:
                parts.append(f"COLLATE={self.inline_sql_literal(table_options.collate)}")
            if table_options.auto_increment is not None:
                parts.append(f"AUTO_INCREMENT={int(table_options.auto_increment)}")
            if table_options.row_format:
                parts.append(f"ROW_FORMAT={table_options.row_format}")
            if table_options.with_system_versioning:
                if not self.supports_system_versioning():
                    from rhosocial.activerecord.backend.dialect.exceptions import (
                        UnsupportedFeatureError,
                    )
                    raise UnsupportedFeatureError(
                        self.name,
                        "WITH SYSTEM VERSIONING",
                        "System-versioned tables require MariaDB 10.3 or later.",
                    )
                parts.append("WITH SYSTEM VERSIONING")

        if expr.partition is not None:
            partition_sql, partition_params = expr.partition.to_sql()
            if partition_sql:
                parts.append(partition_sql.strip())
                all_params.extend(partition_params)

        return ' '.join(parts), tuple(all_params)

    def format_column_definition(
        self,
        expr: "ColumnDefinition",
    ) -> Tuple[str, tuple]:
        """Format a single column definition with MariaDB-specific syntax.

        Accepts both the generic ``ColumnDefinition`` and the MariaDB
        ``MariaDBColumnDefinition``; the latter's MariaDB-only attributes
        (``character_set`` / ``column_format`` / ``storage`` / ``invisible``)
        are formatted here.

        The constraint clauses themselves are **not** spelled here any more.
        Each one goes through :meth:`format_column_constraint`, which formats
        the production (the ``CONSTRAINT <name>`` prefix and the traits) and
        dispatches to the branch. Before the two-level nodes this method
        carried its own switch on the fat node's ``constraint_type`` field and
        knew only five kinds -- a column-level CHECK or a column-level
        REFERENCES was constructed, accepted, and then dropped on the floor,
        on a server that enforces both (see
        :meth:`MariaDBDialect.supports_check_constraint` and
        :meth:`MariaDBDialect.supports_foreign_key_constraint`).
        """
        from rhosocial.activerecord.backend.impl.mariadb.expression.column_types import (
            MariaDBColumnDefinition,
        )

        type_sql, type_params = expr.data_type.to_sql()
        parts = [self.format_identifier(expr.name), type_sql]
        params: List[Any] = list(type_params)

        constraint_parts = []
        for constraint in expr.constraints:
            clause_sql, clause_params = self.format_column_constraint(constraint)
            if clause_sql:
                constraint_parts.append(clause_sql.strip())
                params.extend(clause_params)

        if constraint_parts:
            parts.append(' '.join(constraint_parts))

        attr_sql, attr_params = self.format_column_attributes(expr)
        if attr_sql:
            parts.append(attr_sql.strip())
        params.extend(attr_params)

        if isinstance(expr, MariaDBColumnDefinition):
            if expr.character_set:
                parts.append(f"CHARACTER SET {self.format_identifier(expr.character_set)}")
            if expr.column_format is not None:
                parts.append(f"COLUMN_FORMAT {expr.column_format.value}")
            if expr.storage is not None:
                parts.append(f"STORAGE {expr.storage.value}")
            if expr.invisible:
                parts.append("INVISIBLE")

        if expr.comment is not None:
            comment_sql, _ = self.format_column_comment_clause(expr.comment)
            parts.append(comment_sql.strip())

        if expr.generated_expression is not None:
            gen_sql, gen_params = expr.generated_expression.to_sql()
            parts.append(gen_sql.lstrip())
            params.extend(gen_params)

        return ' '.join(parts), tuple(params)

    def format_table_constraint(
        self,
        expr: "TableConstraint",
    ) -> Tuple[str, tuple]:
        """Format a table-level constraint clause, narrowing what MariaDB lacks.

        The production-level formatting -- the ``CONSTRAINT <name>`` prefix, the
        branch's own body, and the deferral / enforcement traits -- is core's
        and is delegated to unchanged. What stays here is the part that is
        MariaDB's: the kinds this server cannot state at all, refused by name
        rather than formatted into SQL its parser rejects.
        """
        self._require_table_constraint(expr)
        return super().format_table_constraint(expr)

    def _require_table_constraint(self, t_const: "TableConstraint") -> None:
        """Refuse what MariaDB's table-constraint grammar has no slot for.

        Three things, each decided here rather than left to the delegated
        formatting, and each keyed off the **branch class** or the trait rather
        than the removed ``constraint_type`` tag.

        * **CHECK is version-gated** at 10.2.1 (``MARIADB_VERSION_BOUNDARIES
          ['CHECK_CONSTRAINT']``); core's table-level CHECK formatter does not
          ask about that boundary, so a dialect older than it would format a
          clause its server has no token for.
        * **The deferral trait** (``DEFERRABLE`` / ``NOT DEFERRABLE`` /
          ``INITIALLY``) has no grammar here at all -- measured errno 1064 for
          every spelling on 13.1.1 and on 10.2.44 / 10.4.34 / 10.5.29 / 12.0.2 /
          12.1.2 -- so the probe answers ``False`` and the request is refused by
          name rather than dropped.
        * **The enforcement trait** (``ENFORCED`` / ``NOT ENFORCED``) is the
          same on every kind, including CHECK: errno 1064 for both spellings on
          every measured server. The kind is not what decides it, so the
          refusal is stated once here rather than per branch.

        The deferral refusal also happens to be the only way this backend can
        refuse it: core's ``DDLColumnMixin.format_table_constraint`` raises
        ``UnsupportedFeatureError`` in that branch without importing the name
        first (``ddl_column.py``, introduced by core's S3 commit ``8448dfb5``),
        so delegating an unsupported deferral request raises
        ``UnboundLocalError`` instead. Refusing before the delegation is both
        the correct narrowing and a way around that defect. A subclass that
        answers ``True`` for ``supports_deferrable_constraint`` is not refused
        here and reaches core's formatting.

        Refusing ENFORCED here as well is not about that defect -- core's
        refusal would work -- but about the spelling: core's message names the
        trait as ``ENFORCED/NOT ENFORCED constraint``, which does not tell a
        caller which of the two it asked for. The pair is consumed one spelling
        at a time, so each side is refused by its own name.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import (
            UnsupportedFeatureError,
        )
        from rhosocial.activerecord.backend.expression import TableCheckConstraint

        if not self.supports_deferrable_constraint() and (
            t_const.deferrable
            or t_const.not_deferrable
            or t_const.initially_deferred
            or t_const.initially_immediate
        ):
            if t_const.deferrable or t_const.not_deferrable:
                feature = "CONSTRAINT DEFERRABLE" if t_const.deferrable else "CONSTRAINT NOT DEFERRABLE"
            else:
                feature = (
                    "CONSTRAINT INITIALLY DEFERRED"
                    if t_const.initially_deferred
                    else "CONSTRAINT INITIALLY IMMEDIATE"
                )
            raise UnsupportedFeatureError(
                self.name,
                feature,
                f"{self.name} does not support {feature}.",
            )

        if (t_const.enforced or t_const.not_enforced) and not self.supports_constraint_enforced():
            feature = "CONSTRAINT ENFORCED" if t_const.enforced else "CONSTRAINT NOT ENFORCED"
            raise UnsupportedFeatureError(
                self.name,
                feature,
                f"{self.name} does not support {feature}.",
            )

        if not isinstance(t_const.branch, TableCheckConstraint):
            return
        if not self.supports_check_constraint():
            raise UnsupportedFeatureError(
                self.name,
                "CHECK constraint",
                f"{self.name} does not support CHECK constraints.",
            )

    def format_column_constraint(self, expr: "ColumnConstraint") -> Tuple[str, tuple]:
        """Format a column-level constraint clause, refusing what has no slot for it.

        Two narrowings live here, both of them facts about MariaDB's column
        definition grammar rather than about the server's capabilities as a
        whole, and both of them invisible to a probe.

        **A name.** ``CONSTRAINT <symbol>`` in a **column definition** is
        accepted for exactly one kind and refused with **errno 1064 / SQLSTATE
        42000** for the rest. Measured on **13.1.1** (scenario ``mariadb_131rc``,
        TLSv1.2), every one of these is a syntax error::

            u  INT CONSTRAINT uq_u UNIQUE                 -- 1064
            u  INT CONSTRAINT uq_u UNIQUE KEY             -- 1064
            u  INT UNIQUE KEY CONSTRAINT uq_u             -- 1064
            id INT CONSTRAINT pk_id PRIMARY KEY           -- 1064
            id INT PRIMARY KEY CONSTRAINT pk_id           -- 1064
            c  INT CONSTRAINT ck_c CHECK (c > 0)          -- 1064
            c  INT CHECK (c > 0) CONSTRAINT ck_c          -- 1064

        and the one that works is the column-level foreign key::

            p  INT CONSTRAINT fk_p REFERENCES parent (id)   -- accepted
                -> CONSTRAINT `fk_p` FOREIGN KEY (`p`) REFERENCES `parent` (`id`)
            p  INT REFERENCES parent (id) CONSTRAINT fk_p   -- 1064

        So the name has to precede the ``REFERENCES``, and it is the *only*
        column-level kind with a slot for it.

        **The enforcement trait.** ``[NOT] ENFORCED`` is refused for every kind
        on every measured server -- errno 1064, ``near 'ENFORCED'`` / ``near
        'NOT ENFORCED'`` -- and the column level is no exception. Core refuses
        it too, through ``_format_constraint_enforcement``, but names the trait
        as ``ENFORCED/NOT ENFORCED constraint``; refusing it here says which of
        the two the caller asked for.

        The refusals happen here rather than in core's
        :meth:`format_column_constraint` because that method is the public seam
        that formats the prefix and the traits, and overriding it is what lets
        this backend keep the family-level answer
        (:meth:`MariaDBDialect.supports_constraint_naming` -- ``True``, from the
        table level) separate from the column-level one, which is narrower than
        any single boolean.

        Both are tightenings: before the two-level nodes the name was accepted
        by the node and then ignored by the formatter, so a caller asking for a
        named column constraint silently got an unnamed one.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import (
            UnsupportedFeatureError,
        )
        from rhosocial.activerecord.backend.expression import ColumnForeignKeyConstraint

        if expr.name and not isinstance(expr.branch, ColumnForeignKeyConstraint):
            raise UnsupportedFeatureError(
                self.name,
                "CONSTRAINT name on a column constraint",
                f"{self.name} accepts a CONSTRAINT name on a column constraint "
                f"only before REFERENCES.",
            )

        if (expr.enforced or expr.not_enforced) and not self.supports_constraint_enforced():
            feature = "CONSTRAINT ENFORCED" if expr.enforced else "CONSTRAINT NOT ENFORCED"
            raise UnsupportedFeatureError(
                self.name,
                feature,
                f"{self.name} does not support {feature}.",
            )

        return super().format_column_constraint(expr)

    def format_column_primary_key_constraint(self, expr: "ColumnPrimaryKeyConstraint") -> Tuple[str, tuple]:
        """Format the column-level ``PRIMARY KEY`` branch, with MariaDB's ``AUTO_INCREMENT``.

        S3 put the flag where the grammar puts it -- on
        :class:`ColumnPrimaryKeyConstraint` -- so this is where it is spelled.
        MariaDB spells it as a bare marker after ``PRIMARY KEY``, and it is
        routed through :meth:`format_auto_increment_clause` so the marker the
        server sees is the one ``supports_auto_increment_column`` answered for
        rather than a string appended behind the probe's back.

        Measured on **13.1.1**: ``id INT PRIMARY KEY AUTO_INCREMENT NOT NULL``
        is accepted and auto-increments, so the marker does not have to precede
        the key the way the CREATE TABLE reference page spells it
        (``NOT NULL AUTO_INCREMENT PRIMARY KEY``) -- both orders were measured
        accepted, and this is the order the branch puts them in.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import (
            UnsupportedFeatureError,
        )

        if not self.supports_primary_key_constraint():
            raise UnsupportedFeatureError(
                self.name,
                "PRIMARY KEY column constraint",
                f"{self.name} does not support PRIMARY KEY constraints.",
            )
        return " PRIMARY KEY", ()

    def format_references_clause(self, expr: "ReferencesClause") -> Tuple[str, tuple]:
        """MariaDB's spaced ``REFERENCES <table> (<columns>)`` spelling.

        Created from the declared clause rather than by rewriting core's formatted
        SQL: the column list is the one part MariaDB spells differently, and a
        formatter stays a pure function of the expression it was handed.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
        from rhosocial.activerecord.backend.dialect.mixins.ddl_table import (
            normalize_foreign_key_match_type,
        )
        from rhosocial.activerecord.backend.expression.objects import Table
        from rhosocial.activerecord.backend.expression.statements import ReferentialAction

        if not isinstance(expr.referenced_table, Table):
            raise TypeError(
                f"ReferencesClause.referenced_table must be a Table, "
                f"got {type(expr.referenced_table).__name__}"
            )
        if not expr.referenced_columns:
            raise ValueError("REFERENCES clause requires at least one referenced column.")
        ref_cols_str = ", ".join(self.format_identifier(col) for col in expr.referenced_columns)
        result = f"REFERENCES {expr.referenced_table.to_sql()[0]} ({ref_cols_str})"
        if expr.match_type is not None:
            match_type = normalize_foreign_key_match_type(expr.match_type)
            if not self.supports_fk_match():
                raise UnsupportedFeatureError(
                    self.name, "FOREIGN KEY MATCH",
                    f"{self.name} does not support MATCH for foreign keys."
                )
            result += f" MATCH {match_type.value}"
        on_delete = (
            self._referential_action_value(expr.on_delete)
            if expr.on_delete is not None
            else None
        )
        if on_delete is not None and on_delete != ReferentialAction.NO_ACTION.value:
            if not self.supports_foreign_key_on_delete():
                raise UnsupportedFeatureError(
                    self.name, "FOREIGN KEY ON DELETE",
                    f"{self.name} does not support ON DELETE for foreign keys."
                )
            result += f" ON DELETE {on_delete}"
        on_update = (
            self._referential_action_value(expr.on_update)
            if expr.on_update is not None
            else None
        )
        if on_update is not None and on_update != ReferentialAction.NO_ACTION.value:
            if not self.supports_foreign_key_on_update():
                raise UnsupportedFeatureError(
                    self.name, "FOREIGN KEY ON UPDATE",
                    f"{self.name} does not support ON UPDATE for foreign keys."
                )
            result += f" ON UPDATE {on_update}"
        has_deferral = (
            expr.deferrable
            or expr.not_deferrable
            or expr.initially_deferred
            or expr.initially_immediate
        )
        if has_deferral and not self.supports_deferrable_constraint():
            raise UnsupportedFeatureError(
                self.name, "DEFERRABLE / INITIALLY clause on a foreign key"
            )
        if expr.deferrable or expr.not_deferrable:
            result += " DEFERRABLE" if expr.deferrable else " NOT DEFERRABLE"
        if expr.initially_deferred or expr.initially_immediate:
            result += " INITIALLY DEFERRED" if expr.initially_deferred else " INITIALLY IMMEDIATE"
        return result, ()

    def format_table_foreign_key_constraint(
        self, expr: "TableForeignKeyConstraint"
    ) -> Tuple[str, tuple]:
        """Format a table-level ``FOREIGN KEY`` with MariaDB's spaced column list.

        MariaDB's own DDL -- the spelling ``SHOW CREATE TABLE`` writes back --
        sets the referenced column list off with a space, ``FOREIGN KEY (`d`)
        REFERENCES `p` (`id`)``, and this backend's formatting did the same
        before the two-level nodes: the old ``format_table_constraint`` spelled
        the whole clause itself. Keeping the space is what makes the migration
        byte-preserving rather than a silent re-spelling, so this backend's
        ``format_references_clause`` formats the spaced body directly.

        The referential actions and ``MATCH`` still ride the shared
        ``ReferencesClause`` machinery, so the capability probes stay consulted
        (``supports_fk_match`` refuses ``MATCH`` on this server; see
        :meth:`MariaDBDialect.supports_fk_on_update` for the ``ON UPDATE
        CASCADE`` / CHECK conflict measured at 10.5).

        The **column-level** ``REFERENCES`` keeps core's unspaced spelling: it
        went through ``format_references_clause`` before the migration too, and
        the two levels were not alike then either. Changing one of them here
        would be a re-spelling the server was never asked about.

        Raises:
            ValueError: The local columns, the referenced columns or the
                referenced table are missing.
        """
        from rhosocial.activerecord.backend.expression.statements import (
            ReferencesClause,
        )

        if not expr.columns:
            raise ValueError(
                "FOREIGN KEY constraint must have at least one local column specified."
            )
        referenced_table, referenced_columns = expr.references
        if not referenced_columns:
            raise ValueError(
                "FOREIGN KEY constraint must have at least one foreign key column specified."
            )
        if not referenced_table:
            raise ValueError("FOREIGN KEY constraint must have a foreign key table specified.")
        cols_str = ", ".join(self.format_identifier(c) for c in expr.columns)
        references = ReferencesClause(
            self,
            referenced_table,
            list(referenced_columns),
            on_delete=expr.on_delete,
            on_update=expr.on_update,
            match_type=expr.match_type,
        )
        # This backend's ``format_references_clause`` override formats the
        # spaced column list directly, so the clause needs no post-processing.
        ref_sql, ref_params = self.format_references_clause(references)
        return f"FOREIGN KEY ({cols_str}) {ref_sql}", tuple(ref_params)

    def format_index_definition(self, expr: "IndexDefinition") -> Tuple[str, tuple]:
        """Format an inline index definition (MariaDB-specific)."""
        parts = []

        if expr.unique:
            parts.append("UNIQUE")

        parts.append("INDEX")
        parts.append(self.format_identifier(expr.name))

        cols_str = ', '.join(self.format_identifier(c) for c in expr.columns)
        parts.append(f"({cols_str})")

        if expr.type:
            parts.append(f"USING {expr.type}")

        return ' '.join(parts), ()

    def _format_storage_options(self, storage_options: Dict[str, Any]) -> str:
        parts = []
        for key, value in storage_options.items():
            formatted = self.inline_sql_literal(value)
            parts.append(f"{key}={formatted}")
        return ' '.join(parts)


__all__ = ['MariaDBTableMixin']


class MariaDBRenameTableMixin:
    """MariaDB RENAME TABLE support.

    MariaDB supports atomic multi-table renames:

        RENAME TABLE t1 TO t2 [, t3 TO t4, ...]

    MariaDB-specific extensions:
    - ``TABLE`` or ``TABLES`` keyword (no semantic difference)
    - Statement-level ``IF EXISTS`` (MariaDB 10.5+)
    - ``WAIT n | NOWAIT`` lock wait timeout (MariaDB 10.3+)
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_rename_table(self) -> bool:
        return True

    def supports_multi_table_rename(self) -> bool:
        return True

    def supports_rename_table_if_exists(self) -> bool:
        """Whether statement-level IF EXISTS is supported.

        MariaDB 10.5+ supports ``RENAME TABLE IF EXISTS`` so that a
        missing source table does not raise an error.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RENAME_TABLE_IF_EXISTS'])

    def supports_rename_table_wait(self) -> bool:
        """Whether WAIT n | NOWAIT lock wait option is supported.

        MariaDB 10.3+ allows setting a lock wait timeout per statement.

        Returns:
            True if MariaDB version >= 10.3.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RENAME_TABLE_WAIT'])

    def format_rename_table_statement(
        self,
        expr: "MariaDBRenameTableStatement",
    ) -> Tuple[str, tuple]:
        """Format a MariaDB ``RENAME TABLE ...`` statement."""
        expr.validate(strict=self.strict_validation)

        if expr.if_exists:
            if not self.supports_rename_table_if_exists():
                raise UnsupportedFeatureError(
                    self.name,
                    "RENAME TABLE IF EXISTS",
                    "Statement-level IF EXISTS requires MariaDB 10.5 or later."
                )
            head = "RENAME TABLE IF EXISTS"
        else:
            head = "RENAME TABLE"

        wait = None
        if expr.nowait:
            wait = "NOWAIT"
        elif expr.wait is not None:
            wait = f"WAIT {int(expr.wait)}"
        if wait is not None and not self.supports_rename_table_wait():
            raise UnsupportedFeatureError(
                self.name,
                "RENAME TABLE WAIT/NOWAIT",
                "WAIT/NOWAIT lock wait timeout requires MariaDB 10.3 or later."
            )

        # Each side of every pair is a relation and formats through
        # `format_table_object`. That is what makes `RENAME TABLE app.a TO
        # app.b` expressible: the database is a slot on the object rather than
        # something spliced into a string on both sides.
        #
        # `WAIT`/`NOWAIT` attaches to the first pair's source table only, so
        # it is placed while that pair is being created. Splicing it in by
        # splitting a finished string on " TO " used to work by accident and
        # would break on any table whose name contained those characters.
        pairs = []
        for position, (old_table, new_table) in enumerate(expr.renames):
            old_sql, _ = old_table.to_sql()
            new_sql, _ = new_table.to_sql()
            if wait is not None and position == 0:
                old_sql = f"{old_sql} {wait}"
            pairs.append(f"{old_sql} TO {new_sql}")

        parts = [head]
        parts.append(", ".join(pairs))
        return " ".join(parts), ()


class MariaDBAlterTableMixin:
    """MariaDB ALTER TABLE statement-level options.

    MariaDB-specific extensions over the generic ALTER TABLE form:
    - Statement-level ``IF EXISTS`` (MariaDB 10.5+)
    - ``WAIT n | NOWAIT`` lock wait timeout (MariaDB 10.3+)
    - ``RENAME INDEX`` (MariaDB 10.5.3+)
    """
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_alter_table_if_exists(self) -> bool:
        """Whether statement-level ALTER TABLE IF EXISTS is supported.

        MariaDB 10.5+ supports ``ALTER TABLE IF EXISTS tbl_name ...`` so a
        missing table does not raise an error.

        Returns:
            True if MariaDB version >= 10.5.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RENAME_TABLE_IF_EXISTS'])

    def supports_alter_table_wait(self) -> bool:
        """Whether ALTER TABLE WAIT n | NOWAIT is supported.

        MariaDB 10.3+ allows setting a metadata lock wait timeout.

        Returns:
            True if MariaDB version >= 10.3.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['RENAME_TABLE_WAIT'])

    def supports_rename_index(self) -> bool:
        """Whether ALTER TABLE ... RENAME INDEX is supported.

        MariaDB 10.5.3+ supports renaming an index via ALTER TABLE.

        Returns:
            True if MariaDB version >= 10.5.3.
        """
        return self.version_at_least((10, 5, 3))

    def format_alter_table_statement(
        self, expr: "AlterTableStatement"
    ) -> Tuple[str, tuple]:
        """Format a MariaDB ``ALTER TABLE ...`` statement.

        Injects the MariaDB-specific statement-level qualifiers ``IF EXISTS``
        (10.5+) and ``WAIT n | NOWAIT`` (10.3+) from the typed fields of
        ``MariaDBAlterTableExpression``, then falls back to the generic action
        formatting.

        Raises:
            TypeError: ``expr.table`` is not a Table, or an entry of
                ``expr.actions`` is not an AlterTableAction. A view or an index
                would otherwise be named as if it were the table being altered.
        """
        from rhosocial.activerecord.backend.expression.objects import Table
        from rhosocial.activerecord.backend.expression.statements import (
            AlterTableAction,
        )
        from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
            MariaDBAlterTableExpression,
        )

        if not isinstance(expr.table, Table):
            raise TypeError(
                f"AlterTableStatement.table must be a Table, "
                f"got {type(expr.table).__name__}"
            )
        head = "ALTER TABLE"
        # The MariaDB-only qualifiers (``if_exists``, ``wait``, ``nowait``)
        # belong to the MariaDB node's contract: the core statement declares
        # none of them, so which fields exist is a question about the class
        # and is answered with isinstance rather than probed off the instance.
        if isinstance(expr, MariaDBAlterTableExpression):
            if expr.if_exists:
                if not self.supports_alter_table_if_exists():
                    raise UnsupportedFeatureError(
                        self.name,
                        "ALTER TABLE IF EXISTS",
                        "Statement-level IF EXISTS requires MariaDB 10.5 or later."
                    )
                head += " IF EXISTS"

        # The statement holds the table as a schema object, so a caller that knows
        # the database can say so and the namespace survives into the SQL
        # instead of being retyped as a bare name.
        table_sql, _ = expr.table.to_sql()
        table_part = f"{head} {table_sql}"

        wait = None
        if isinstance(expr, MariaDBAlterTableExpression):
            if expr.nowait:
                wait = "NOWAIT"
            elif expr.wait is not None:
                wait = f"WAIT {int(expr.wait)}"
        if wait is not None:
            if not self.supports_alter_table_wait():
                raise UnsupportedFeatureError(
                    self.name,
                    "ALTER TABLE WAIT/NOWAIT",
                    "WAIT/NOWAIT lock wait timeout requires MariaDB 10.3 or later."
                )
            table_part += f" {wait}"

        all_params = []
        parts = [table_part]
        # AlterTableAction is an abstract base and cannot be instantiated, so
        # this reports that the entry is not an implementation of it rather
        # than naming a concrete type. Checked here because the call below
        # invokes `action.to_sql()` directly, and a non-action carrying the
        # wrong `format_method` would format as valid SQL.
        action = expr.action
        if not isinstance(action, AlterTableAction):
            raise TypeError(
                f"AlterTableStatement.action must be an AlterTableAction implementation, "
                f"got {type(action).__name__}"
            )
        action_part, action_params = action.to_sql()
        all_params.extend(action_params)
        parts.append(action_part)
        return " ".join(parts), tuple(all_params)

    def format_mariadb_alter_table_algorithm_lock_statement(
        self, expr: "MariaDBAlterTableAlgorithmLockStatement"
    ) -> Tuple[str, tuple]:
        """Format ``ALTER TABLE <t> [FORCE] [, ALGORITHM=...] [, LOCK=...]``.

        ``ALGORITHM`` and ``LOCK`` are MariaDB alter specifications; ``FORCE``
        is a table-rebuild alter specification. The statement-level ``IF EXISTS``
        and ``WAIT``/``NOWAIT`` qualifiers are formatted with the same version
        gates as ``ALTER TABLE ...`` actions.
        """
        from rhosocial.activerecord.backend.expression.objects import Table
        from rhosocial.activerecord.backend.impl.mariadb.expression.statements.alter_table_specs import (
            MariaDBAlterTableAlgorithmLockStatement,
        )

        if not isinstance(expr, MariaDBAlterTableAlgorithmLockStatement):
            raise TypeError(
                "format_mariadb_alter_table_algorithm_lock_statement requires a "
                f"MariaDBAlterTableAlgorithmLockStatement, got {type(expr).__name__}"
            )
        if not isinstance(expr.table, str) or not expr.table.strip():
            raise ValueError("ALTER TABLE algorithm/lock requires a non-empty table name")

        head = "ALTER TABLE"
        if expr.if_exists:
            if not self.supports_alter_table_if_exists():
                raise UnsupportedFeatureError(
                    self.name,
                    "ALTER TABLE IF EXISTS",
                    "Statement-level IF EXISTS requires MariaDB 10.5 or later.",
                )
            head += " IF EXISTS"

        table_sql, _ = self.format_table_object(Table(self, expr.table, catalog_name=expr.schema))
        table_part = f"{head} {table_sql}"

        if expr.nowait or expr.wait is not None:
            if not self.supports_alter_table_wait():
                raise UnsupportedFeatureError(
                    self.name,
                    "ALTER TABLE WAIT/NOWAIT",
                    "WAIT/NOWAIT lock wait timeout requires MariaDB 10.3 or later.",
                )
            if expr.nowait and expr.wait is not None:
                raise ValueError("ALTER TABLE WAIT/NOWAIT: specify only one of nowait or wait")
            if expr.nowait:
                table_part += " NOWAIT"
            else:
                if isinstance(expr.wait, bool) or not isinstance(expr.wait, int):
                    raise TypeError(
                        "ALTER TABLE WAIT expects a non-negative integer, got "
                        f"{type(expr.wait).__name__}"
                    )
                if expr.wait < 0:
                    raise ValueError(
                        f"ALTER TABLE WAIT expects a non-negative integer, got {expr.wait!r}"
                    )
                table_part += f" WAIT {expr.wait}"

        specs = []
        if expr.force:
            specs.append("FORCE")
        if expr.algorithm is not None:
            algorithm = self._normalize_mariadb_alter_algorithm(expr.algorithm)
            specs.append(f"ALGORITHM={algorithm}")
        if expr.lock is not None:
            lock = self._normalize_mariadb_alter_lock(expr.lock)
            specs.append(f"LOCK={lock}")

        if not specs:
            raise ValueError(
                "ALTER TABLE algorithm/lock requires at least one of: FORCE, ALGORITHM, LOCK"
            )

        return f"{table_part} " + ", ".join(specs), ()

    @staticmethod
    def _normalize_mariadb_alter_algorithm(value: Any) -> str:
        if not isinstance(value, str):
            raise TypeError(
                f"ALTER TABLE ALGORITHM must be a string, got {type(value).__name__}"
            )
        normalized = " ".join(value.strip().upper().split())
        allowed = {"DEFAULT", "INPLACE", "COPY", "NOCOPY", "INSTANT"}
        if normalized not in allowed:
            raise ValueError(
                f"Unsupported MariaDB ALTER TABLE ALGORITHM: {value!r}; "
                f"expected one of {sorted(allowed)}"
            )
        return normalized

    @staticmethod
    def _normalize_mariadb_alter_lock(value: Any) -> str:
        if not isinstance(value, str):
            raise TypeError(
                f"ALTER TABLE LOCK must be a string, got {type(value).__name__}"
            )
        normalized = " ".join(value.strip().upper().split())
        allowed = {"DEFAULT", "NONE", "SHARED", "EXCLUSIVE"}
        if normalized not in allowed:
            raise ValueError(
                f"Unsupported MariaDB ALTER TABLE LOCK: {value!r}; "
                f"expected one of {sorted(allowed)}"
            )
        return normalized

    def format_mariadb_alter_table_order_by_statement(
        self, expr: "MariaDBAlterTableOrderByStatement"
    ) -> Tuple[str, tuple]:
        """Format ``ALTER TABLE <t> ORDER BY <col> [ASC|DESC] [, ...]``."""
        from rhosocial.activerecord.backend.expression.objects import Table
        from rhosocial.activerecord.backend.impl.mariadb.expression.statements.alter_table_specs import (
            MariaDBAlterTableOrderByStatement,
        )

        if not isinstance(expr, MariaDBAlterTableOrderByStatement):
            raise TypeError(
                "format_mariadb_alter_table_order_by_statement requires a "
                f"MariaDBAlterTableOrderByStatement, got {type(expr).__name__}"
            )
        if not isinstance(expr.table, str) or not expr.table.strip():
            raise ValueError("ALTER TABLE ORDER BY requires a non-empty table name")

        head = "ALTER TABLE"
        if expr.if_exists:
            if not self.supports_alter_table_if_exists():
                raise UnsupportedFeatureError(
                    self.name,
                    "ALTER TABLE IF EXISTS",
                    "Statement-level IF EXISTS requires MariaDB 10.5 or later.",
                )
            head += " IF EXISTS"

        table_sql, _ = self.format_table_object(Table(self, expr.table, catalog_name=expr.schema))
        table_part = f"{head} {table_sql}"

        if expr.nowait or expr.wait is not None:
            if not self.supports_alter_table_wait():
                raise UnsupportedFeatureError(
                    self.name,
                    "ALTER TABLE WAIT/NOWAIT",
                    "WAIT/NOWAIT lock wait timeout requires MariaDB 10.3 or later.",
                )
            if expr.nowait and expr.wait is not None:
                raise ValueError("ALTER TABLE WAIT/NOWAIT: specify only one of nowait or wait")
            if expr.nowait:
                table_part += " NOWAIT"
            else:
                if isinstance(expr.wait, bool) or not isinstance(expr.wait, int):
                    raise TypeError(
                        "ALTER TABLE WAIT expects a non-negative integer, got "
                        f"{type(expr.wait).__name__}"
                    )
                if expr.wait < 0:
                    raise ValueError(
                        f"ALTER TABLE WAIT expects a non-negative integer, got {expr.wait!r}"
                    )
                table_part += f" WAIT {expr.wait}"

        if not expr.columns:
            raise ValueError("ALTER TABLE ORDER BY requires at least one column")

        items = []
        for item in expr.columns:
            if isinstance(item, str):
                name = item
                direction = None
            elif isinstance(item, (tuple, list)) and len(item) == 2:
                name, direction = item
            else:
                raise TypeError(
                    "ORDER BY item must be a column name string or a (name, direction) pair, "
                    f"got {type(item).__name__}"
                )
            if not isinstance(name, str) or not name.strip():
                raise TypeError("ORDER BY column name must be a non-empty string")
            formatted = self.format_identifier(name)
            if direction is None:
                items.append(formatted)
            else:
                if not isinstance(direction, str):
                    raise TypeError(
                        f"ORDER BY direction must be a string, got {type(direction).__name__}"
                    )
                normalized = direction.strip().upper()
                if normalized not in {"ASC", "DESC"}:
                    raise ValueError(
                        f"ORDER BY direction must be 'ASC' or 'DESC', got {direction!r}"
                    )
                items.append(f"{formatted} {normalized}")

        return f"{table_part} ORDER BY " + ", ".join(items), ()

    def format_rename_index_statement(
        self,
        expr: "MariaDBRenameIndexStatement",
    ) -> Tuple[str, tuple]:
        """Format MariaDB ``ALTER TABLE ... RENAME INDEX``.

        Raises:
            TypeError: One of the three objects is the wrong kind. Each carries
                its own ``format_method``, so a table passed where an index
                belongs would format as valid SQL naming the table.
        """
        from rhosocial.activerecord.backend.expression.objects import Index, Table

        # Three schema objects, each with its own ``format_*_object``: the
        # table it lives on, and the index before and after its rename. The
        # slots are the node's declared fields, so they are read by name
        # rather than probed for.
        for name, value, kind in (
            ("table", expr.table, Table),
            ("old_index", expr.old_index, Index),
            ("new_index", expr.new_index, Index),
        ):
            if not isinstance(value, kind):
                raise TypeError(
                    f"MariaDBRenameIndexStatement.{name} must be a "
                    f"{kind.__name__}, got {type(value).__name__}"
                )
        expr.validate(strict=self.strict_validation)

        if not self.supports_rename_index():
            raise UnsupportedFeatureError(
                self.name,
                "RENAME INDEX",
                "ALTER TABLE ... RENAME INDEX requires MariaDB 10.5.3 or later."
            )

        # Three schema objects, each formatted by its own `format_*_object`:
        # the table it lives on, and the index before and after its rename.
        table_sql, _ = expr.table.to_sql()
        old_sql, _ = expr.old_index.to_sql()
        new_sql, _ = expr.new_index.to_sql()
        return (
            f"ALTER TABLE {table_sql} RENAME INDEX {old_sql} TO {new_sql}",
            ()
        )
