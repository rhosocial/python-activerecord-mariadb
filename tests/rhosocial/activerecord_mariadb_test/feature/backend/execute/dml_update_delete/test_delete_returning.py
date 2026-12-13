# tests/rhosocial/activerecord_mariadb_test/feature/backend/execute/dml_update_delete/test_delete_returning.py
"""``DELETE ... RETURNING`` hands back the rows the statement removed.

MariaDB accepts the clause from 10.2. A delete that matches no row still
succeeds: the server returns an empty result set, and the statement must report
zero affected rows rather than inventing a row or failing.
"""

import pytest
from rhosocial.activerecord.backend.expression import Column, ComparisonPredicate, Parameter
from rhosocial.activerecord.backend.options import DeleteOptions

pytestmark = [pytest.mark.feature]


def _delete_returning(backend, table: str, row_id: int, columns):
    predicate = ComparisonPredicate(
        backend.dialect,
        "=",
        Column(backend.dialect, "id"),
        Parameter(backend.dialect, row_id),
    )
    return backend.delete(DeleteOptions(table=table, where=predicate, returning_columns=columns))


def test_a_delete_with_returning_returns_the_removed_row(mariadb_backend):
    backend = mariadb_backend
    if not backend.dialect.supports_returning_delete():
        pytest.skip("DELETE ... RETURNING requires MariaDB 10.2+")

    backend.execute("DROP TABLE IF EXISTS t_delete_returning")
    backend.execute("CREATE TABLE t_delete_returning (id INT PRIMARY KEY, v INT)")
    backend.execute("INSERT INTO t_delete_returning VALUES (1, 10)")
    try:
        result = _delete_returning(backend, "t_delete_returning", 1, ["id", "v"])

        assert result.affected_rows == 1
        assert result.data == [{"id": 1, "v": 10}]
        assert backend.fetch_one("SELECT COUNT(*) AS c FROM t_delete_returning")["c"] == 0
    finally:
        backend.execute("DROP TABLE IF EXISTS t_delete_returning")


def test_a_delete_that_matches_no_row_returns_an_empty_set(mariadb_backend):
    backend = mariadb_backend
    if not backend.dialect.supports_returning_delete():
        pytest.skip("DELETE ... RETURNING requires MariaDB 10.2+")

    backend.execute("DROP TABLE IF EXISTS t_delete_returning_stale")
    backend.execute("CREATE TABLE t_delete_returning_stale (id INT PRIMARY KEY, v INT)")
    backend.execute("INSERT INTO t_delete_returning_stale VALUES (2, 20)")
    try:
        # The first delete removes the row; the second is the stale one.
        backend.delete(
            DeleteOptions(
                table="t_delete_returning_stale",
                where=ComparisonPredicate(
                    backend.dialect,
                    "=",
                    Column(backend.dialect, "id"),
                    Parameter(backend.dialect, 2),
                ),
            )
        )
        result = _delete_returning(backend, "t_delete_returning_stale", 2, ["id", "v"])

        assert result.affected_rows == 0
        assert result.data == []
        assert backend.fetch_one("SELECT COUNT(*) AS c FROM t_delete_returning_stale")["c"] == 0
    finally:
        backend.execute("DROP TABLE IF EXISTS t_delete_returning_stale")
