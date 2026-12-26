# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/ddl/test_alter_table_algorithm_lock.py
"""MariaDB ``ALTER TABLE ... ALGORITHM/LOCK/FORCE`` rendering.

MariaDB accepts ``ALGORITHM`` and ``LOCK`` as alter specifications and
``FORCE`` as a rebuild specification. The node is backend-proprietary.

Pure-construction tests: no database connection is required.
"""

import pytest

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBAlterTableAlgorithmLockStatement,
)


@pytest.fixture
def dialect():
    return MariaDBDialect((11, 4, 0))


class TestRendering:
    def test_force_only(self, dialect):
        sql, params = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", force=True
        ).to_sql()
        assert sql == "ALTER TABLE `users` FORCE"
        assert params == ()

    def test_algorithm_only(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", algorithm="INPLACE"
        ).to_sql()
        assert sql == "ALTER TABLE `users` ALGORITHM=INPLACE"

    def test_lock_only(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", lock="NONE"
        ).to_sql()
        assert sql == "ALTER TABLE `users` LOCK=NONE"

    def test_algorithm_and_lock(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", algorithm="COPY", lock="SHARED"
        ).to_sql()
        assert sql == "ALTER TABLE `users` ALGORITHM=COPY, LOCK=SHARED"

    def test_force_algorithm_lock(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", force=True, algorithm="INPLACE", lock="NONE"
        ).to_sql()
        assert sql == "ALTER TABLE `users` FORCE, ALGORITHM=INPLACE, LOCK=NONE"

    def test_schema_qualified(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", schema="app", algorithm="INSTANT"
        ).to_sql()
        assert sql == "ALTER TABLE `app`.`users` ALGORITHM=INSTANT"

    def test_if_exists(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", if_exists=True, algorithm="NOCOPY"
        ).to_sql()
        assert sql == "ALTER TABLE IF EXISTS `users` ALGORITHM=NOCOPY"

    def test_wait(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", wait=5, algorithm="INPLACE"
        ).to_sql()
        assert sql == "ALTER TABLE `users` WAIT 5 ALGORITHM=INPLACE"

    def test_nowait(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", nowait=True, lock="NONE"
        ).to_sql()
        assert sql == "ALTER TABLE `users` NOWAIT LOCK=NONE"

    def test_case_normalized(self, dialect):
        sql, _ = MariaDBAlterTableAlgorithmLockStatement(
            dialect, "users", algorithm="inplace", lock="none"
        ).to_sql()
        assert sql == "ALTER TABLE `users` ALGORITHM=INPLACE, LOCK=NONE"


class TestRefusals:
    def test_no_spec_is_refused(self, dialect):
        with pytest.raises(ValueError, match="at least one of"):
            MariaDBAlterTableAlgorithmLockStatement(dialect, "users").to_sql()

    def test_blank_table_is_refused(self, dialect):
        with pytest.raises(ValueError, match="non-empty table name"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "  ", algorithm="INPLACE"
            ).to_sql()

    def test_unknown_algorithm_is_refused(self, dialect):
        with pytest.raises(ValueError, match="Unsupported MariaDB ALTER TABLE ALGORITHM"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "users", algorithm="FAST"
            ).to_sql()

    def test_unknown_lock_is_refused(self, dialect):
        with pytest.raises(ValueError, match="Unsupported MariaDB ALTER TABLE LOCK"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "users", lock="READONLY"
            ).to_sql()

    def test_non_string_algorithm_is_refused(self, dialect):
        with pytest.raises(TypeError, match="ALGORITHM must be a string"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "users", algorithm=1
            ).to_sql()

    def test_non_string_lock_is_refused(self, dialect):
        with pytest.raises(TypeError, match="LOCK must be a string"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "users", lock=1
            ).to_sql()

    def test_nowait_and_wait_conflict(self, dialect):
        with pytest.raises(ValueError, match="only one of"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "users", algorithm="INPLACE", nowait=True, wait=5
            ).to_sql()

    def test_negative_wait_is_refused(self, dialect):
        with pytest.raises(ValueError, match="non-negative integer"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "users", algorithm="INPLACE", wait=-1
            ).to_sql()

    def test_bool_wait_is_refused(self, dialect):
        with pytest.raises(TypeError, match="non-negative integer"):
            MariaDBAlterTableAlgorithmLockStatement(
                dialect, "users", algorithm="INPLACE", wait=True
            ).to_sql()

    def test_wrong_node_kind_is_refused(self, dialect):
        from rhosocial.activerecord.backend.expression.objects import Table

        with pytest.raises(TypeError):
            dialect.format_mariadb_alter_table_algorithm_lock_statement(
                Table(dialect, "users")
            )

    def test_if_exists_requires_version(self):
        d = MariaDBDialect((10, 4, 0))
        with pytest.raises(Exception, match="IF EXISTS"):
            MariaDBAlterTableAlgorithmLockStatement(
                d, "users", if_exists=True, force=True
            ).to_sql()

    def test_wait_requires_version(self):
        d = MariaDBDialect((10, 2, 0))
        with pytest.raises(Exception, match="WAIT/NOWAIT"):
            MariaDBAlterTableAlgorithmLockStatement(
                d, "users", wait=5, force=True
            ).to_sql()
