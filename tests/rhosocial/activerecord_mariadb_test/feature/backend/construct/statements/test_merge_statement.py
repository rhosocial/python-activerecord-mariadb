# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/statements/test_merge_statement.py
"""MariaDB has no MERGE statement and no INSERT conflict clause.

MariaDB's upsert is ``ON DUPLICATE KEY UPDATE`` (covered by the ON CONFLICT
clause tests); a MERGE request is refused rather than emulated. Pure
construction -- no database.
"""

import pytest

from rhosocial.activerecord.backend.dialect import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import (
    Column,
    ComparisonPredicate,
    MergeAction,
    MergeActionType,
    MergeStatement,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.sources import NamedRelationRef
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def test_mariadb_has_no_merge_statement():
    dialect = MariaDBDialect(version=(10, 11, 0))
    assert dialect.supports_merge_statement() is False
    assert dialect.supports_merge_do_nothing() is False
    assert dialect.supports_merge_when_not_matched_by_source() is False


def test_a_merge_statement_is_refused():
    dialect = MariaDBDialect(version=(10, 11, 0))
    statement = MergeStatement(
        dialect,
        target_table=Table(dialect, "tgt"),
        source=NamedRelationRef(dialect, Table(dialect, "src")),
        on_condition=ComparisonPredicate(
            dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
        ),
        when_matched=[
            MergeAction(
                dialect,
                MergeActionType.UPDATE,
                assignments={"name": Column(dialect, "name", "src")},
            )
        ],
    )
    with pytest.raises(UnsupportedFeatureError, match="does not support MERGE"):
        statement.to_sql()
