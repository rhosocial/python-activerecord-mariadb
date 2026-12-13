# tests/rhosocial/activerecord_mariadb_test/feature/backend/execute/query/test_typed_expression_roundtrip.py
"""
Round-trip checks for typed expression nodes on the MariaDB backend.

These tests prove that a query built entirely from expression nodes renders and
executes correctly: quoted identifiers, bound values, inlined function
predicates and function calls all reach a real MariaDB server and come back as
typed EXPLAIN results.
"""

import pytest
import pytest_asyncio
from rhosocial.activerecord.backend.expression import (
    AllColumnsWildcard,
    Column,
    ComparisonPredicate,
    FunctionCall,
    Parameter,
    QueryStatement,
    current_timestamp,
    now,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.query_parts import WhereClause
from rhosocial.activerecord.backend.expression.sources import NamedRelationRef

from rhosocial.activerecord.backend.impl.mariadb.explain import MariaDBExplainResult

_SETUP_SQL = """
    DROP TABLE IF EXISTS typed_roundtrip;

    CREATE TABLE typed_roundtrip (
        id         INT          NOT NULL AUTO_INCREMENT PRIMARY KEY,
        label      VARCHAR(20)  NOT NULL,
        created_at DATETIME     DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB;

    INSERT INTO typed_roundtrip (label, created_at) VALUES
        ('zz_bound_9', '2099-01-01 00:00:00'), ('other', '2000-01-01 00:00:00');
"""

_CLEANUP_SQL = """
    DROP TABLE IF EXISTS typed_roundtrip;
"""


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="function")
def typed_backend(mariadb_backend_single):
    """Sync backend with an isolated typed-expression table."""
    mariadb_backend_single.executescript(_SETUP_SQL)
    yield mariadb_backend_single
    try:
        mariadb_backend_single.executescript(_CLEANUP_SQL)
    except Exception:
        pass


@pytest_asyncio.fixture(scope="function")
async def async_typed_backend(async_mariadb_backend):
    """Async backend with an isolated typed-expression table."""
    await async_mariadb_backend.executescript(_SETUP_SQL)
    yield async_mariadb_backend
    try:
        await async_mariadb_backend.executescript(_CLEANUP_SQL)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Typed query helpers
# ---------------------------------------------------------------------------


def _select_label(dialect):
    return QueryStatement(
        dialect,
        select=[Column(dialect, "label")],
        from_=NamedRelationRef(dialect, Table(dialect, "typed_roundtrip")),
    )


def _filtered_query(dialect, condition):
    return QueryStatement(
        dialect,
        select=[AllColumnsWildcard(dialect)],
        from_=NamedRelationRef(dialect, Table(dialect, "typed_roundtrip")),
        where=WhereClause(dialect, condition=condition),
    )


# ---------------------------------------------------------------------------
# Identifier quoting
# ---------------------------------------------------------------------------


class TestIdentifierQuotingRoundtrip:
    def test_sync(self, typed_backend):
        dialect = typed_backend.dialect
        query = _select_label(dialect)
        sql, params = query.to_sql()

        assert "`label`" in sql
        assert "`typed_roundtrip`" in sql
        assert params == ()

        result = typed_backend.explain(query)
        assert isinstance(result, MariaDBExplainResult)
        assert result.sql.upper().startswith("EXPLAIN")
        assert "typed_roundtrip" in result.sql.lower()

    @pytest.mark.asyncio
    async def test_async(self, async_typed_backend):
        dialect = async_typed_backend.dialect
        query = _select_label(dialect)
        sql, params = query.to_sql()

        assert "`label`" in sql
        assert "`typed_roundtrip`" in sql
        assert params == ()

        result = await async_typed_backend.explain(query)
        assert isinstance(result, MariaDBExplainResult)
        assert result.sql.upper().startswith("EXPLAIN")
        assert "typed_roundtrip" in result.sql.lower()


# ---------------------------------------------------------------------------
# Parameter binding
# ---------------------------------------------------------------------------


class TestParameterPredicateRoundtrip:
    def test_sync(self, typed_backend):
        dialect = typed_backend.dialect
        predicate = ComparisonPredicate(
            dialect, "=", Column(dialect, "label"), Parameter(dialect, "zz_bound_9")
        )
        query = _filtered_query(dialect, predicate)
        sql, params = query.to_sql()

        assert params == ("zz_bound_9",)
        assert "zz_bound_9" not in sql
        assert isinstance(typed_backend.explain(query), MariaDBExplainResult)
        assert len(typed_backend.fetch_all(*query.to_sql())) == 1

    @pytest.mark.asyncio
    async def test_async(self, async_typed_backend):
        dialect = async_typed_backend.dialect
        predicate = ComparisonPredicate(
            dialect, "=", Column(dialect, "label"), Parameter(dialect, "zz_bound_9")
        )
        query = _filtered_query(dialect, predicate)
        sql, params = query.to_sql()

        assert params == ("zz_bound_9",)
        assert "zz_bound_9" not in sql
        assert isinstance(await async_typed_backend.explain(query), MariaDBExplainResult)
        assert len(await async_typed_backend.fetch_all(*query.to_sql())) == 1


# ---------------------------------------------------------------------------
# Timestamp function predicates
# ---------------------------------------------------------------------------


class TestTimestampFunctionPredicateRoundtrip:
    def test_sync(self, typed_backend):
        dialect = typed_backend.dialect
        for factory in (now, current_timestamp):
            function = factory(dialect)
            predicate = ComparisonPredicate(dialect, ">=", Column(dialect, "created_at"), function)
            query = _filtered_query(dialect, predicate)
            sql, params = query.to_sql()

            assert function.to_sql()[0] in sql
            assert params == ()
            assert isinstance(typed_backend.explain(query), MariaDBExplainResult)
            assert len(typed_backend.fetch_all(*query.to_sql())) == 1

    @pytest.mark.asyncio
    async def test_async(self, async_typed_backend):
        dialect = async_typed_backend.dialect
        for factory in (now, current_timestamp):
            function = factory(dialect)
            predicate = ComparisonPredicate(dialect, ">=", Column(dialect, "created_at"), function)
            query = _filtered_query(dialect, predicate)
            sql, params = query.to_sql()

            assert function.to_sql()[0] in sql
            assert params == ()
            assert isinstance(await async_typed_backend.explain(query), MariaDBExplainResult)
            assert len(await async_typed_backend.fetch_all(*query.to_sql())) == 1


# ---------------------------------------------------------------------------
# Function calls in the select list
# ---------------------------------------------------------------------------


class TestFunctionCallPredicateRoundtrip:
    def test_sync(self, typed_backend):
        dialect = typed_backend.dialect
        query = QueryStatement(
            dialect,
            select=[FunctionCall(dialect, "UPPER", Column(dialect, "label"), alias="upper_label")],
            from_=NamedRelationRef(dialect, Table(dialect, "typed_roundtrip")),
        )
        sql, params = query.to_sql()

        assert "UPPER" in sql
        assert "`label`" in sql
        assert params == ()
        rows = typed_backend.fetch_all(*query.to_sql())
        assert {row["upper_label"] for row in rows} == {"ZZ_BOUND_9", "OTHER"}

    @pytest.mark.asyncio
    async def test_async(self, async_typed_backend):
        dialect = async_typed_backend.dialect
        query = QueryStatement(
            dialect,
            select=[FunctionCall(dialect, "UPPER", Column(dialect, "label"), alias="upper_label")],
            from_=NamedRelationRef(dialect, Table(dialect, "typed_roundtrip")),
        )
        sql, params = query.to_sql()

        assert "UPPER" in sql
        assert "`label`" in sql
        assert params == ()
        rows = await async_typed_backend.fetch_all(*query.to_sql())
        assert {row["upper_label"] for row in rows} == {"ZZ_BOUND_9", "OTHER"}
