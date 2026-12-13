"""
Schema diff: detect an added column (and ordinal-position shift).

MariaDB column order is significant. Adding a column in the middle of a
table shifts the ordinal position of subsequent columns, which the
``MariaDBSchemaDiffer`` reports.

Supported versions: MariaDB 10.2+
"""
from rhosocial.activerecord.migration.manager import TableMigrationManager  # noqa: E402

# ============================================================
# SECTION: Setup (necessary for execution, reference only)
# ============================================================
import os
from rhosocial.activerecord.backend.impl.mariadb.backend import MariaDBBackend
from rhosocial.activerecord.backend.impl.mariadb.config import MariaDBConnectionConfig
from rhosocial.activerecord.backend.expression.objects import (
    Table,
)


if __name__ == "__main__":
    config = MariaDBConnectionConfig(
        host=os.getenv("MARIADB_HOST", "localhost"),
        port=int(os.getenv("MARIADB_PORT", "3306")),
        database=os.getenv("MARIADB_DATABASE", "test"),
        username=os.getenv("MARIADB_USER", "root"),
        password=os.getenv("MARIADB_PASSWORD", ""),
        charset="utf8mb4",
    )
    backend = MariaDBBackend(connection_config=config)
    backend.connect()
    backend.introspect_and_adapt()
    dialect = backend.dialect

    # Clean up any leftover tables
    from rhosocial.activerecord.backend.expression import (  # noqa: E402
        DropTableStatement,
        CreateTableStatement,
        ColumnDefinition,
        ColumnConstraint,
        ColumnPrimaryKeyConstraint,
        ColumnNotNullConstraint,
    )
    from rhosocial.activerecord.backend.expression.types import (  # noqa: E402
        IntegerType, VarCharType,
    )

    expr = DropTableStatement(dialect, Table(dialect, "users"), if_exists=True)
    sql, params = expr.to_sql()
    backend.execute(sql, params)

    # Baseline table: id, name, email
    expr = CreateTableStatement(
        dialect=dialect, table=Table(dialect, 'users'), columns=[
            ColumnDefinition(dialect, "id"[0], TableMigrationManager.integer_auto_increment_parts(dialect, IntegerType(dialect))[0],
                constraints=[
                    ColumnConstraint(dialect, branch=ColumnNotNullConstraint(dialect)),
                    ColumnConstraint(dialect, branch=ColumnPrimaryKeyConstraint(dialect)),
                ], attributes=TableMigrationManager.integer_auto_increment_parts(dialect, IntegerType(dialect))[1]),
            ColumnDefinition(dialect, "name", VarCharType(dialect, 100)),
            ColumnDefinition(dialect, "email", VarCharType(dialect, 255)),
        ]
    )
    sql, params = expr.to_sql()
    backend.execute(sql, params)

    # ============================================================
    # SECTION: Business Logic (the pattern to learn)
    # ============================================================
    from rhosocial.activerecord.backend.schema import (  # noqa: E402
        SyncSchemaSnapshotBuilder,
    )
    from rhosocial.activerecord.backend.impl.mariadb.schema.differ import (  # noqa: E402
        MariaDBSchemaDiffer,
    )
    from rhosocial.activerecord.backend.expression.statements.ddl_alter import (  # noqa: E402
        AlterTableStatement, AddColumnAction,
    )
    builder = SyncSchemaSnapshotBuilder(backend.introspector, dialect)
    snapshot_before = builder.build()

    # Add `age` column — appended after the existing columns
    add_col = AddColumnAction(dialect, ColumnDefinition(dialect, "age", IntegerType(dialect)))
    alter_expr = AlterTableStatement(dialect, Table(dialect, "users"), add_col)
    sql, params = alter_expr.to_sql()
    backend.execute(sql, params)

    snapshot_after = builder.build()

    differ = MariaDBSchemaDiffer()
    diff = differ.compare(snapshot_before, snapshot_after)

    # ============================================================
    # SECTION: Execution (run the expression)
    # ============================================================
    print(f"Modified tables: {diff.modified_tables}")

    if "users" in diff.table_diffs:
        td = diff.table_diffs["users"]
        for cd in td.column_diffs:
            kind = "added" if cd.is_added else "modified" if cd.is_modified else "removed"
            old_pos = cd.old.ordinal_position if cd.old else "-"
            new_pos = cd.new.ordinal_position if cd.new else "-"
            print(f"  Column '{cd.column_name}': {kind} (ordinal: {old_pos}->{new_pos})")

    # ============================================================
    # SECTION: Teardown (necessary for execution, reference only)
    # ============================================================
    expr = DropTableStatement(dialect, Table(dialect, "users"), if_exists=True)
    sql, params = expr.to_sql()
    backend.execute(sql, params)
    backend.disconnect()
