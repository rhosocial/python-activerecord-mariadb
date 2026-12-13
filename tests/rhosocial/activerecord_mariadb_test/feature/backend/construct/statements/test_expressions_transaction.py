# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/statements/test_expressions_transaction.py
"""Tests for MariaDB transaction expression classes.

MariaDB Transaction Behavior:
- Isolation level must be set BEFORE START TRANSACTION using SET TRANSACTION
- START TRANSACTION can include READ ONLY / READ WRITE modes
- The dialect's format_begin_transaction_statement() only returns START TRANSACTION
- SetTransactionStatement is used for isolation level settings
"""
import pytest
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.errors import UnsupportedIsolationLevelError
from rhosocial.activerecord.backend.expression.statements.transaction import (
    BeginTransactionStatement,
    CommitStatement,
    RollbackStatement,
    SavepointStatement,
    ReleaseSavepointStatement,
    SetTransactionStatement,
)
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.transaction import MariaDBTransactionManager
from rhosocial.activerecord.backend.transaction import IsolationLevel


class TestMariaDBBeginTransactionExpression:
    """Tests for MariaDB BeginTransactionStatement."""

    def test_basic_begin(self, mariadb_dialect):
        """Test basic START TRANSACTION."""
        expr = BeginTransactionStatement(mariadb_dialect)
        sql, params = expr.to_sql()
        assert sql == "START TRANSACTION"
        assert params == ()

    def test_begin_with_isolation_level_returns_only_start(self, mariadb_dialect):
        """Test that isolation level is set via SET TRANSACTION before START TRANSACTION."""
        expr = BeginTransactionStatement(mariadb_dialect)
        expr.with_isolation_level(IsolationLevel.SERIALIZABLE)
        sql, params = expr.to_sql()
        assert "SET TRANSACTION ISOLATION LEVEL" in sql
        assert "START TRANSACTION" in sql
        assert params == ()
        assert not mariadb_dialect.supports_isolation_level_in_begin()

    def test_begin_read_only(self, mariadb_dialect):
        """Test START TRANSACTION READ ONLY."""
        expr = BeginTransactionStatement(mariadb_dialect)
        expr.read_only()
        sql, params = expr.to_sql()
        assert sql == "START TRANSACTION READ ONLY"
        assert params == ()

    @pytest.mark.parametrize("level", [
        IsolationLevel.READ_UNCOMMITTED,
        IsolationLevel.READ_COMMITTED,
        IsolationLevel.REPEATABLE_READ,
        IsolationLevel.SERIALIZABLE,
    ])
    def test_begin_with_isolation_returns_start_transaction(self, mariadb_dialect, level):
        """Test that isolation level is set via SET TRANSACTION before START TRANSACTION."""
        expr = BeginTransactionStatement(mariadb_dialect)
        expr.with_isolation_level(level)
        sql, params = expr.to_sql()
        assert "SET TRANSACTION ISOLATION LEVEL" in sql
        assert "START TRANSACTION" in sql
        assert params == ()


class TestMariaDBSetTransactionExpression:
    """Tests for MariaDB SetTransactionStatement."""

    def test_set_isolation_level(self, mariadb_dialect):
        """Test SET TRANSACTION ISOLATION LEVEL."""
        expr = SetTransactionStatement(mariadb_dialect)
        expr.with_isolation_level(IsolationLevel.SERIALIZABLE)
        sql, params = expr.to_sql()
        assert sql == "SET TRANSACTION ISOLATION LEVEL SERIALIZABLE"
        assert params == ()

    @pytest.mark.parametrize("level,expected_name", [
        (IsolationLevel.READ_UNCOMMITTED, "READ UNCOMMITTED"),
        (IsolationLevel.READ_COMMITTED, "READ COMMITTED"),
        (IsolationLevel.REPEATABLE_READ, "REPEATABLE READ"),
        (IsolationLevel.SERIALIZABLE, "SERIALIZABLE"),
    ])
    def test_all_isolation_levels(self, mariadb_dialect, level, expected_name):
        """Test all isolation levels in SET TRANSACTION."""
        expr = SetTransactionStatement(mariadb_dialect)
        expr.with_isolation_level(level)
        sql, params = expr.to_sql()
        assert expected_name in sql
        assert params == ()

    def test_set_read_only(self, mariadb_dialect):
        """Test SET TRANSACTION READ ONLY."""
        expr = SetTransactionStatement(mariadb_dialect)
        expr.read_only()
        sql, params = expr.to_sql()
        assert sql == "SET TRANSACTION READ ONLY"
        assert params == ()

    def test_set_read_write(self, mariadb_dialect):
        """Test SET TRANSACTION READ WRITE."""
        expr = SetTransactionStatement(mariadb_dialect)
        expr.read_write()
        sql, params = expr.to_sql()
        assert sql == "SET TRANSACTION READ WRITE"
        assert params == ()


class TestMariaDBCommitRollback:
    """Tests for MariaDB COMMIT and ROLLBACK."""

    def test_commit(self, mariadb_dialect):
        """Test COMMIT statement."""
        expr = CommitStatement(mariadb_dialect)
        sql, params = expr.to_sql()
        assert sql == "COMMIT"
        assert params == ()

    def test_rollback(self, mariadb_dialect):
        """Test ROLLBACK statement."""
        expr = RollbackStatement(mariadb_dialect)
        sql, params = expr.to_sql()
        assert sql == "ROLLBACK"
        assert params == ()

    def test_rollback_to_savepoint(self, mariadb_dialect):
        """Test ROLLBACK TO SAVEPOINT statement."""
        expr = RollbackStatement(mariadb_dialect)
        expr.to_savepoint("my_savepoint")
        sql, params = expr.to_sql()
        assert "ROLLBACK" in sql
        assert "SAVEPOINT" in sql
        assert params == ()


class TestMariaDBSavepoint:
    """Tests for MariaDB SAVEPOINT operations."""

    def test_savepoint(self, mariadb_dialect):
        """Test SAVEPOINT statement."""
        expr = SavepointStatement(mariadb_dialect, "my_savepoint")
        sql, params = expr.to_sql()
        assert "SAVEPOINT" in sql
        assert "my_savepoint" in sql
        assert params == ()

    def test_release_savepoint(self, mariadb_dialect):
        """Test RELEASE SAVEPOINT statement."""
        expr = ReleaseSavepointStatement(mariadb_dialect, "my_savepoint")
        sql, params = expr.to_sql()
        assert "RELEASE SAVEPOINT" in sql
        assert "my_savepoint" in sql
        assert params == ()


class TestMariaDBTransactionCapabilities:
    """Tests for MariaDB transaction capabilities."""

    def test_supports_transaction_mode(self, mariadb_dialect):
        """Test MariaDB supports transaction mode."""
        assert mariadb_dialect.supports_transaction_mode()

    def test_supports_isolation_level_in_begin(self, mariadb_dialect):
        """Test MariaDB does not support isolation level in BEGIN."""
        assert not mariadb_dialect.supports_isolation_level_in_begin()

    def test_isolation_level_switches_match_mariadb_grammar(self, mariadb_dialect):
        """The per-level switches answer MariaDB's SET TRANSACTION grammar."""
        assert mariadb_dialect.supports_isolation_level_read_uncommitted() is True
        assert mariadb_dialect.supports_isolation_level_read_committed() is True
        assert mariadb_dialect.supports_isolation_level_repeatable_read() is True
        assert mariadb_dialect.supports_isolation_level_serializable() is True
        assert mariadb_dialect.supports_isolation_level_snapshot() is False

    def test_suggested_isolation_levels_are_the_four_standard_ones(self, mariadb_dialect):
        """The derived suggestion lists the four spellings MariaDB accepts."""
        assert mariadb_dialect.suggest_isolation_levels().levels == (
            IsolationLevel.READ_UNCOMMITTED,
            IsolationLevel.READ_COMMITTED,
            IsolationLevel.REPEATABLE_READ,
            IsolationLevel.SERIALIZABLE,
        )

    def test_supports_read_only_transaction(self, mariadb_dialect):
        """Test MariaDB supports READ ONLY transactions."""
        assert mariadb_dialect.supports_read_only_transaction()

    def test_supports_deferrable_transaction(self, mariadb_dialect):
        """Test MariaDB does not support DEFERRABLE transactions."""
        assert not mariadb_dialect.supports_deferrable_transaction()

    def test_supports_savepoint(self, mariadb_dialect):
        """Test MariaDB supports savepoints."""
        assert mariadb_dialect.supports_savepoint()


class TestMariaDBDeferrableIsConsumed:
    """Both deferrable spellings are refused by name, never dropped.

    ``[NOT] DEFERRABLE`` was previously an ``Optional[bool]`` on the
    expression; now each spelling is its own parameter, and the transaction
    formatters read both. MariaDB answers ``supports_deferrable_transaction()``
    False, so each requested spelling must raise ``UnsupportedFeatureError``
    naming it.
    """

    def test_begin_deferrable_refused_by_name(self, mariadb_dialect):
        expr = BeginTransactionStatement(mariadb_dialect, deferrable=True)
        with pytest.raises(UnsupportedFeatureError) as excinfo:
            expr.to_sql()
        assert "TRANSACTION DEFERRABLE" in str(excinfo.value)

    def test_begin_not_deferrable_refused_by_name(self, mariadb_dialect):
        expr = BeginTransactionStatement(mariadb_dialect, not_deferrable=True)
        with pytest.raises(UnsupportedFeatureError) as excinfo:
            expr.to_sql()
        assert "TRANSACTION NOT DEFERRABLE" in str(excinfo.value)

    def test_set_transaction_deferrable_refused_by_name(self, mariadb_dialect):
        expr = SetTransactionStatement(mariadb_dialect, deferrable=True)
        with pytest.raises(UnsupportedFeatureError) as excinfo:
            expr.to_sql()
        assert "TRANSACTION DEFERRABLE" in str(excinfo.value)

    def test_set_transaction_not_deferrable_refused_by_name(self, mariadb_dialect):
        expr = SetTransactionStatement(mariadb_dialect, not_deferrable=True)
        with pytest.raises(UnsupportedFeatureError) as excinfo:
            expr.to_sql()
        assert "TRANSACTION NOT DEFERRABLE" in str(excinfo.value)

    def test_begin_deferrable_renders_when_probe_declares_it(self):
        """A subclass that declares the capability gets the spelling it asked for."""

        class DeclaringDialect(MariaDBDialect):
            def supports_deferrable_transaction(self) -> bool:
                return True

        dialect = DeclaringDialect((10, 6, 0))
        sql, _ = BeginTransactionStatement(dialect, deferrable=True).to_sql()
        assert sql.endswith(" DEFERRABLE"), sql
        sql, _ = BeginTransactionStatement(dialect, not_deferrable=True).to_sql()
        assert sql.endswith(" NOT DEFERRABLE"), sql


class _DialectOnlyBackend:
    """Minimal backend stand-in: the manager's setter needs only the dialect."""

    def __init__(self, dialect):
        self.dialect = dialect


class TestMariaDBIsolationLevelGate:
    """The manager applies the dialect's answer instead of downgrading."""

    def _manager(self) -> MariaDBTransactionManager:
        return MariaDBTransactionManager(_DialectOnlyBackend(MariaDBDialect((10, 6, 0))))

    def test_setter_accepts_a_supported_level(self):
        manager = self._manager()
        manager.isolation_level = IsolationLevel.REPEATABLE_READ
        assert manager.isolation_level is IsolationLevel.REPEATABLE_READ

    def test_setter_refuses_snapshot_and_leaves_level_unchanged(self):
        manager = self._manager()
        manager.isolation_level = IsolationLevel.SERIALIZABLE
        with pytest.raises(UnsupportedIsolationLevelError, match="SNAPSHOT"):
            manager.isolation_level = IsolationLevel.SNAPSHOT
        assert manager.isolation_level is IsolationLevel.SERIALIZABLE
