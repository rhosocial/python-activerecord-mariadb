# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/statements/test_insert_on_conflict_clauses.py
"""Tests for MariaDB ON CONFLICT (ON DUPLICATE KEY UPDATE) clause capability.

Covers:
- Capability switches: single clause supported, multiple clauses rejected.
- Single ON DUPLICATE KEY UPDATE rendering (regression for the previous
  infinite-recursion in MariaDBDMLOperationMixin.format_on_conflict_clause).
- Multiple ON CONFLICT clauses rejected by the generic gate.
"""

import pytest

from rhosocial.activerecord.backend.dialect import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import (
    InsertStatement,
    Parameter,
    OnConflictClause,
    ProposedValue,
    ValuesSource,
)
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import MariaDBInsertExpression
from rhosocial.activerecord.backend.expression.objects import (
    Table,
)


@pytest.fixture
def dialect():
    return MariaDBDialect(version=(10, 6, 0))


class TestMariaDBOnConflictCapabilities:
    """Capability switch tests."""

    def test_supports_on_conflict_clause(self, dialect):
        assert dialect.supports_on_conflict_clause() is True

    def test_the_clause_cannot_name_a_target(self, dialect):
        """ON DUPLICATE KEY fires on any unique violation."""
        assert dialect.supports_on_conflict_target() is False

    def test_the_clause_has_no_do_nothing(self, dialect):
        """INSERT IGNORE is not DO NOTHING: it also swallows unrelated errors."""
        assert dialect.supports_on_conflict_do_nothing() is False

    def test_the_clause_can_write_the_proposed_value(self, dialect):
        assert dialect.supports_on_conflict_do_update() is True

    def test_the_update_branch_has_no_where(self, dialect):
        assert dialect.supports_on_conflict_update_where() is False

    def test_does_not_support_multiple_on_conflict_clauses(self, dialect):
        assert dialect.supports_multiple_on_conflict_clauses() is False

    def test_multiple_on_conflict_clauses_rejected(self, dialect):
        """MariaDB ON DUPLICATE KEY UPDATE allows only one clause per INSERT."""
        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1)]])
        clause1 = OnConflictClause(dialect, conflict_target=["col_a"], do_nothing=True)
        clause2 = OnConflictClause(dialect, conflict_target=["col_b"], do_nothing=True)
        expr = InsertStatement(dialect, into=Table(dialect, "t"), source=source, on_conflict=[clause1, clause2])

        with pytest.raises(UnsupportedFeatureError, match="multiple ON CONFLICT clauses"):
            expr.to_sql()


class TestMariaDBOnConflictRendering:
    """SQL rendering tests for a single ON CONFLICT (ON DUPLICATE KEY) clause."""

    def test_on_duplicate_key_update(self, dialect):
        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1), Parameter(dialect, "new")]])
        clause = OnConflictClause(
            dialect,
            None,
            update_assignments={"name": ProposedValue(dialect, "name")},
        )
        expr = InsertStatement(
            dialect, into=Table(dialect, "users"), columns=["id", "name"], source=source, on_conflict=clause
        )
        sql, params = expr.to_sql()
        assert sql == (
            'INSERT INTO `users` (`id`, `name`) VALUES (%s, %s) '
            'ON DUPLICATE KEY UPDATE `name` = VALUES(`name`)'
        )
        assert params == (1, "new")

    def test_a_named_target_is_refused(self, dialect):
        """The clause cannot honour the uniqueness the caller names."""
        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1)]])
        clause = OnConflictClause(
            dialect, ["id"], update_assignments={"name": Parameter(dialect, "x")}
        )
        expr = InsertStatement(
            dialect, into=Table(dialect, "users"), columns=["id"], source=source, on_conflict=clause
        )

        with pytest.raises(UnsupportedFeatureError, match="cannot name the uniqueness"):
            expr.to_sql()

    def test_an_update_branch_where_is_refused(self, dialect):
        """ON DUPLICATE KEY UPDATE has no WHERE on the update branch."""
        from rhosocial.activerecord.backend.expression import ComparisonPredicate

        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1)]])
        clause = OnConflictClause(
            dialect,
            None,
            update_assignments={"name": ProposedValue(dialect, "name")},
            update_where=ComparisonPredicate(
                dialect, ">", Parameter(dialect, 0), Parameter(dialect, 1)
            ),
        )
        expr = InsertStatement(
            dialect, into=Table(dialect, "users"), columns=["id"], source=source, on_conflict=clause
        )
        with pytest.raises(UnsupportedFeatureError, match="no WHERE on the update branch"):
            expr.to_sql()

    def test_a_named_constraint_is_refused(self, dialect):
        """There is no ON CONSTRAINT form; the conflict fires on any key."""
        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1)]])
        clause = OnConflictClause(
            dialect, None, do_nothing=True, conflict_constraint="ux_users_id"
        )
        expr = InsertStatement(
            dialect, into=Table(dialect, "users"), columns=["id"], source=source, on_conflict=clause
        )
        with pytest.raises(UnsupportedFeatureError, match="cannot name a constraint"):
            expr.to_sql()

    def test_do_nothing_is_refused(self, dialect):
        """There is no DO NOTHING form; the old no-op UPDATE is gone."""
        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1)]])
        clause = OnConflictClause(dialect, None, do_nothing=True)
        expr = InsertStatement(dialect, into=Table(dialect, "users"), columns=["id"], source=source, on_conflict=clause)

        with pytest.raises(UnsupportedFeatureError, match="no DO NOTHING clause"):
            expr.to_sql()

    def test_insert_ignore_and_replace_still_work(self, dialect):
        """REPLACE INTO / INSERT IGNORE remain unaffected by the capability gate."""
        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1)]])

        expr = MariaDBInsertExpression(
            dialect, into=Table(dialect, "users"), columns=["id"], source=source, replace=True
        )
        sql, _ = expr.to_sql()
        assert sql.startswith('REPLACE INTO `users`')

        expr = MariaDBInsertExpression(
            dialect, into=Table(dialect, "users"), columns=["id"], source=source, ignore=True
        )
        sql, _ = expr.to_sql()
        assert sql.startswith('INSERT IGNORE INTO `users`')
