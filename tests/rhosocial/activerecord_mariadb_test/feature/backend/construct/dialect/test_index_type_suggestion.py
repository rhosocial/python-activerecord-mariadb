# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/dialect/test_index_type_suggestion.py
"""MariaDB lists the two members of its ``USING`` clause.

``BTREE`` and ``HASH`` are the values ``CREATE INDEX ... USING <type>`` accepts
for ordinary indexes. ``FULLTEXT`` and ``SPATIAL`` are index kinds, not
``USING`` types, so the suggestion does not list them. Rendering is pinned
without a server: the expression layer builds the statement text.
"""

import pytest
from rhosocial.activerecord.backend.expression.objects import Index, Table
from rhosocial.activerecord.backend.expression.statements import CreateIndexStatement
from rhosocial.activerecord.backend.suggestion.definitions import IndexTypeSuggestion
from rhosocial.activerecord.backend.suggestion.protocols import IndexTypeSuggestionSupport

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def test_suggestion_lists_the_two_using_types(mariadb_dialect):
    suggestion = mariadb_dialect.suggest_index_types()

    assert isinstance(mariadb_dialect, IndexTypeSuggestionSupport)
    assert isinstance(suggestion, IndexTypeSuggestion)
    assert suggestion.published is True
    assert suggestion.types == ("BTREE", "HASH")


@pytest.mark.parametrize(
    "name, verdict",
    [
        ("BTREE", "listed"),
        ("btree", "listed"),
        ("HASH", "listed"),
        ("hash", "listed"),
        ("FULLTEXT", "unlisted"),
        ("SPATIAL", "unlisted"),
        ("RTREE", "unlisted"),
    ],
)
def test_verdicts_match_the_using_clause(name, verdict):
    suggestion = MariaDBDialect(version=(11, 4, 0)).suggest_index_types()

    assert suggestion.listed(name) is (verdict == "listed")
    assert suggestion.verdict(name) == verdict


def test_an_unpublished_set_is_not_an_empty_set():
    """Core keeps "no set" distinct from "the member is absent"."""
    suggestion = IndexTypeSuggestion(types=(), published=False)

    assert suggestion.verdict("BTREE") == "unpublished"


@pytest.mark.parametrize("index_type", ["BTREE", "HASH"])
def test_create_index_renders_the_suggested_type(mariadb_dialect, index_type):
    statement = CreateIndexStatement(
        dialect=mariadb_dialect,
        index=Index(mariadb_dialect, "idx_users_age"),
        table=Table(mariadb_dialect, "users"),
        columns=["age"],
        index_type=index_type,
    )

    sql, params = statement.to_sql()

    assert sql == f"CREATE INDEX `idx_users_age` ON `users` USING {index_type} (`age`)"
    assert params == ()


def test_every_suggested_type_renders(mariadb_dialect):
    """No member of the published set is a word the renderer cannot use."""
    suggestion = mariadb_dialect.suggest_index_types()

    for index_type in suggestion.types:
        sql, _ = CreateIndexStatement(
            dialect=mariadb_dialect,
            index=Index(mariadb_dialect, "idx_users_age"),
            table=Table(mariadb_dialect, "users"),
            columns=["age"],
            index_type=index_type,
        ).to_sql()
        assert f"USING {index_type}" in sql
