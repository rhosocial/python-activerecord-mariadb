# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/ddl/test_alter_table_system_versioning.py
"""MariaDB ALTER TABLE ADD/DROP SYSTEM VERSIONING rendering.

Pure-construction tests: no database connection is required.
"""

import pytest

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBAlterTableSystemVersioningStatement,
)


@pytest.fixture
def dialect():
    return MariaDBDialect((11, 4, 0))


class TestRendering:
    def test_add_system_versioning(self, dialect):
        sql, params = MariaDBAlterTableSystemVersioningStatement(
            dialect, "users", enable=True
        ).to_sql()
        assert sql == "ALTER TABLE `users` ADD SYSTEM VERSIONING"
        assert params == ()

    def test_drop_system_versioning(self, dialect):
        sql, params = MariaDBAlterTableSystemVersioningStatement(
            dialect, "users", enable=False
        ).to_sql()
        assert sql == "ALTER TABLE `users` DROP SYSTEM VERSIONING"
        assert params == ()

    def test_schema_qualified(self, dialect):
        sql, _ = MariaDBAlterTableSystemVersioningStatement(
            dialect, "users", enable=True, schema="app"
        ).to_sql()
        assert sql == "ALTER TABLE `app`.`users` ADD SYSTEM VERSIONING"


class TestRefusals:
    def test_blank_table_is_refused(self, dialect):
        with pytest.raises(ValueError, match="non-empty table name"):
            MariaDBAlterTableSystemVersioningStatement(
                dialect, "  ", enable=True
            ).to_sql()
