# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/dialect/test_order_by_nulls.py
import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import Column, OrderByItem
from rhosocial.activerecord.backend.expression.query_parts.query_parts import NullsOrder, SortDirection
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def test_mariadb_nulls_ordering_capability_and_default():
    d = MariaDBDialect()
    assert d.supports_nulls_first_last() is False
    assert d.default_nulls_order(SortDirection.ASC) == NullsOrder.FIRST
    assert d.default_nulls_order(SortDirection.DESC) == NullsOrder.LAST


def test_mariadb_rejects_explicit_nulls_order_without_emulation():
    d = MariaDBDialect()
    with pytest.raises(UnsupportedFeatureError):
        OrderByItem(d, Column(d, "id"), "asc", "first").to_sql()
