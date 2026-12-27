# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/dialect/test_lateral_and_setop_contract.py
"""MariaDB: LATERAL as a plain source, and compound clauses refused by name.

``supports_lateral_join`` answers True unconditionally on this backend, so a
lateral source renders through the shared formatter as ``LATERAL (...) AS alias``
with the join around it carried by the join clause.

The set-operation half pins two corrections:

* the two dead probes (``supports_intersect_all`` / ``supports_except_all``)
  named an ``ALL`` form the operation word set has no member for; they are gone,
  and the vendor protocol that declared them is gone: after the dead members
  went, it named exactly what core ``SetOperationSupport`` declares;
* ``supports_set_operation_for_update`` answers False: MySQL/MariaDB refuse a
  locking clause for a query that takes part in a ``UNION``, so a locked arm is
  refused with the arm named instead of rendered as if the clause applied.

Result-level ``ORDER BY`` / ``LIMIT`` is advertised; a per-arm trailing clause is
refused, because MariaDB's per-branch clause placement is not measured here and
a guessed placement would be invalid SQL.
"""
import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import (
    Column,
    ForUpdateClause,
    LimitOffsetClause,
    OrderByClause,
    QueryStatement,
    SetOperationStatement,
    Subquery,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.query_parts import JoinClause, JoinType
from rhosocial.activerecord.backend.expression.sources import NamedRelationRef
from rhosocial.activerecord.backend.expression.sources.query_sources import (
    LateralExpression,
    SetOperation,
)
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


@pytest.fixture
def dialect() -> MariaDBDialect:
    return MariaDBDialect((10, 6, 0))


def _arm(dialect, table="a", **clauses):
    return QueryStatement(dialect, select=[Column(dialect, "id")], from_=table, **clauses)


def test_lateral_renders_as_a_plain_source(dialect):
    lateral = LateralExpression(
        dialect, Subquery(dialect, "SELECT item_id FROM order_items"), alias="items"
    )

    sql, params = lateral.to_sql()

    assert sql == 'LATERAL (SELECT item_id FROM order_items) AS `items`'
    assert params == ()


def test_lateral_joined_with_cross_join(dialect):
    lateral = LateralExpression(
        dialect, Subquery(dialect, "SELECT item_id FROM order_items"), alias="items"
    )
    join = JoinClause(
        dialect,
        left_table=NamedRelationRef(dialect, Table(dialect, "orders")),
        right_table=lateral,
        join_type=JoinType.CROSS,
    )

    sql, params = join.to_sql()

    assert sql == (
        '`orders` CROSS JOIN LATERAL '
        '(SELECT item_id FROM order_items) AS `items`'
    )
    assert params == ()


def test_lateral_sole_from_source_is_refused(dialect):
    lateral = LateralExpression(dialect, Subquery(dialect, "SELECT 1"), alias="w")
    query = QueryStatement(dialect, select=[Column(dialect, "id")], from_=lateral)

    with pytest.raises(ValueError, match="LATERAL"):
        query.to_sql()


def test_the_all_probes_are_gone():
    """No probe names an operation the word set cannot request."""
    dialect = MariaDBDialect((10, 6, 0))

    assert not hasattr(dialect, "supports_intersect_all")
    assert not hasattr(dialect, "supports_except_all")


def test_intersect_and_except_follow_the_10_3_gate():
    old = MariaDBDialect((10, 2, 0))
    new = MariaDBDialect((10, 3, 0))
    left = _arm(old, "a")
    right = _arm(old, "b")

    assert old.supports_intersect() is False
    with pytest.raises(UnsupportedFeatureError, match="INTERSECT"):
        SetOperationStatement(old, op="intersect", parts=[left, right]).to_sql()

    new_left, new_right = _arm(new, "a"), _arm(new, "b")
    sql, _ = SetOperationStatement(new, op="intersect", parts=[new_left, new_right]).to_sql()
    assert " INTERSECT " in sql


def test_for_update_on_a_compound_is_refused(dialect):
    left = _arm(dialect, "a", for_update=ForUpdateClause(dialect))
    right = _arm(dialect, "b")

    assert dialect.supports_set_operation_for_update() is False
    with pytest.raises(ValueError, match=r"arm 0.*FOR UPDATE"):
        SetOperationStatement(dialect, op="union_all", parts=[left, right]).to_sql()


def test_trailing_order_by_and_limit_follow_the_compound(dialect):
    node = SetOperationStatement(
        dialect,
        op="union_all",
        parts=[_arm(dialect, "a"), _arm(dialect, "b")],
        order_by=OrderByClause(dialect, [(Column(dialect, "id"), "DESC")]),
        limit_offset=LimitOffsetClause(dialect, limit=5, offset=1),
    )

    sql, params = node.to_sql()

    assert sql.endswith('ORDER BY `id` DESC LIMIT %s OFFSET %s')
    assert params == (5, 1)


def test_arm_order_by_is_refused_with_the_arm_named(dialect):
    left = _arm(dialect, "a", order_by=OrderByClause(dialect, [Column(dialect, "id")]))
    right = _arm(dialect, "b")

    with pytest.raises(ValueError, match=r"arm 0.*ORDER BY"):
        SetOperation(dialect, op="union_all", left=left, right=right).to_sql()
