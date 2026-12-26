# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/ddl/test_alter_table_order_by.py
"""MariaDB ``ALTER TABLE ... ORDER BY`` rendering.

MariaDB supports reordering table rows via ``ALTER TABLE ... ORDER BY ...``.

Pure-construction tests: no database connection is required.
"""

import pytest

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBAlterTableOrderByStatement,
)


@pytest.fixture
def dialect():
    return MariaDBDialect((11, 4, 0))


class TestRendering:
    def test_single_column(self, dialect):
        sql, params = MariaDBAlterTableOrderByStatement(
            dialect, "users", columns=["name"]
        ).to_sql()
        assert sql == "ALTER TABLE `users` ORDER BY `name`"
        assert params == ()

    def test_multiple_columns(self, dialect):
        sql, _ = MariaDBAlterTableOrderByStatement(
            dialect, "users", columns=["last_name", "first_name"]
        ).to_sql()
        assert sql == "ALTER TABLE `users` ORDER BY `last_name`, `first_name`"

    def test_direction(self, dialect):
        sql, _ = MariaDBAlterTableOrderByStatement(
            dialect,
            "users",
            columns=[("created_at", "DESC"), ("id", "ASC")],
        ).to_sql()
        assert sql == "ALTER TABLE `users` ORDER BY `created_at` DESC, `id` ASC"

    def test_schema_qualified(self, dialect):
        sql, _ = MariaDBAlterTableOrderByStatement(
            dialect, "users", schema="app", columns=["id"]
        ).to_sql()
        assert sql == "ALTER TABLE `app`.`users` ORDER BY `id`"

    def test_if_exists(self, dialect):
        sql, _ = MariaDBAlterTableOrderByStatement(
            dialect, "users", if_exists=True, columns=["id"]
        ).to_sql()
        assert sql == "ALTER TABLE IF EXISTS `users` ORDER BY `id`"

    def test_wait(self, dialect):
        sql, _ = MariaDBAlterTableOrderByStatement(
            dialect, "users", wait=5, columns=["id"]
        ).to_sql()
        assert sql == "ALTER TABLE `users` WAIT 5 ORDER BY `id`"

    def test_nowait(self, dialect):
        sql, _ = MariaDBAlterTableOrderByStatement(
            dialect, "users", nowait=True, columns=["id"]
        ).to_sql()
        assert sql == "ALTER TABLE `users` NOWAIT ORDER BY `id`"


class TestRefusals:
    def test_no_columns_is_refused(self, dialect):
        with pytest.raises(ValueError, match="at least one column"):
            MariaDBAlterTableOrderByStatement(dialect, "users", columns=[]).to_sql()

    def test_blank_table_is_refused(self, dialect):
        with pytest.raises(ValueError, match="non-empty table name"):
            MariaDBAlterTableOrderByStatement(dialect, "  ", columns=["id"]).to_sql()

    def test_bad_direction_is_refused(self, dialect):
        with pytest.raises(ValueError, match="ASC' or 'DESC"):
            MariaDBAlterTableOrderByStatement(
                dialect, "users", columns=[("id", "SIDEWAYS")]
            ).to_sql()

    def test_bad_item_is_refused(self, dialect):
        with pytest.raises(TypeError, match="column name string or a"):
            MariaDBAlterTableOrderByStatement(dialect, "users", columns=[1]).to_sql()

    def test_wrong_node_kind_is_refused(self, dialect):
        from rhosocial.activerecord.backend.expression.objects import Table

        with pytest.raises(TypeError):
            dialect.format_mariadb_alter_table_order_by_statement(Table(dialect, "users"))

    def test_if_exists_requires_version(self):
        d = MariaDBDialect((10, 4, 0))
        with pytest.raises(Exception, match="IF EXISTS"):
            MariaDBAlterTableOrderByStatement(
                d, "users", if_exists=True, columns=["id"]
            ).to_sql()
