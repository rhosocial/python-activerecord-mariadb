# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/dialect/test_explain_format_suggestion.py
"""MariaDB recommends FORMAT=JSON, but only where the grammar carries it.

The suggestion is a value; ``ExplainOptions.resolve`` is what decides whether
it applies. Both answers read the same 10.6 ``EXPLAIN_FORMAT`` boundary, so a
test that pins one also pins the other. No server is needed: the model-path
tests replace the backend's ``fetch_all`` with a recorder.
"""

from typing import Tuple

import pytest
from rhosocial.activerecord.backend.expression import Column, QueryStatement
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.sources import NamedRelationRef
from rhosocial.activerecord.backend.expression.statements import (
    ExplainFormat,
    ExplainOptions,
    ExplainStatement,
)
from rhosocial.activerecord.backend.suggestion.definitions import ExplainFormatSuggestion
from rhosocial.activerecord.backend.suggestion.protocols import ExplainFormatSuggestionSupport
from rhosocial.activerecord.testsuite.feature.query.fixtures.models import User

from rhosocial.activerecord.backend.impl.mariadb.backend import MariaDBBackend
from rhosocial.activerecord.backend.impl.mariadb.config import MariaDBConnectionConfig
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

JSON_MIN_VERSION = (10, 6, 0)


def _dialect(version: Tuple[int, int, int]) -> MariaDBDialect:
    return MariaDBDialect(version=version)


def _render(dialect: MariaDBDialect, **options) -> Tuple[str, tuple]:
    """Render the resolved options around the same one-column SELECT."""
    query = QueryStatement(
        dialect=dialect,
        select=[Column(dialect, "id")],
        from_=NamedRelationRef(dialect, Table(dialect, "users")),
    )
    resolved = ExplainOptions.resolve(dialect, **options)
    return ExplainStatement(dialect, statement=query, options=resolved).to_sql()


def _backend(version: Tuple[int, int, int]) -> MariaDBBackend:
    """A MariaDB backend that is constructed but never connected."""
    return MariaDBBackend(
        connection_config=MariaDBConnectionConfig(host="127.0.0.1", database="no_server"),
        version=version,
    )


def _capture_model_explain(monkeypatch, version, **options) -> str:
    """Run ``User.query().explain(...).aggregate()`` and return the SQL."""
    backend = _backend(version)
    captured = {}

    def record(sql, params, **kwargs):
        captured["sql"] = sql
        captured["params"] = params
        return []

    backend.fetch_all = record
    previous = getattr(User, "__backend__", None)
    monkeypatch.setattr(User, "__backend__", backend)
    try:
        User.query().explain(**options).aggregate()
    finally:
        User.__backend__ = previous
    assert "sql" in captured, "the aggregate path did not reach the backend"
    return captured["sql"]


def test_suggestion_names_json_and_answers_the_protocol(mariadb_dialect):
    suggestion = mariadb_dialect.suggest_explain_format()

    assert isinstance(mariadb_dialect, ExplainFormatSuggestionSupport)
    assert isinstance(suggestion, ExplainFormatSuggestion)
    assert suggestion.format == "JSON"


@pytest.mark.parametrize(
    "version, expected",
    [
        ((10, 2, 0), False),
        ((10, 5, 4), False),
        ((10, 6, 0), True),
        ((10, 11, 0), True),
        ((11, 4, 0), True),
        ((13, 1, 1), True),
    ],
)
def test_recommendation_agrees_with_the_json_switch(version, expected):
    """The value is always JSON; the switch is the version-gated half."""
    dialect = _dialect(version)
    suggestion = dialect.suggest_explain_format()

    assert suggestion.format == "JSON"
    assert dialect.supports_explain_format_json() is expected
    assert dialect.version_at_least(JSON_MIN_VERSION) is expected


@pytest.mark.parametrize(
    "version, expected_format, expected_sql",
    [
        ((10, 5, 4), None, "EXPLAIN SELECT `id` FROM `users`"),
        ((10, 6, 0), ExplainFormat.JSON, "EXPLAIN FORMAT=JSON SELECT `id` FROM `users`"),
        ((11, 4, 0), ExplainFormat.JSON, "EXPLAIN FORMAT=JSON SELECT `id` FROM `users`"),
    ],
)
def test_resolve_applies_the_suggestion_only_where_supported(
    version, expected_format, expected_sql
):
    sql, params = _render(_dialect(version))

    assert params == ()
    assert sql == expected_sql


def test_an_explicit_format_beats_the_suggestion():
    dialect = _dialect((11, 4, 0))

    sql, _ = _render(dialect, format=ExplainFormat.TRADITIONAL)

    assert sql == "EXPLAIN FORMAT=TRADITIONAL SELECT `id` FROM `users`"


def test_a_named_format_suppresses_the_suggestion():
    """``format_name`` is a caller choice too, even though MariaDB ignores it."""
    dialect = _dialect((11, 4, 0))

    options = ExplainOptions.resolve(dialect, format_name="JSON")

    assert options.format is None


def test_model_query_explain_resolves_to_json(monkeypatch):
    """The public model path, not a hand-built ExplainStatement."""
    sql = _capture_model_explain(monkeypatch, (11, 4, 0))

    assert sql == "EXPLAIN FORMAT=JSON SELECT * FROM `users`"


def test_model_query_explain_stays_plain_before_10_6(monkeypatch):
    """A 10.2--10.5 server has no FORMAT clause, so the suggestion is dropped."""
    sql = _capture_model_explain(monkeypatch, (10, 5, 4))

    assert sql == "EXPLAIN SELECT * FROM `users`"
    assert "FORMAT" not in sql


def test_model_query_explicit_format_still_wins(monkeypatch):
    sql = _capture_model_explain(monkeypatch, (11, 4, 0), format=ExplainFormat.TRADITIONAL)

    assert sql == "EXPLAIN FORMAT=TRADITIONAL SELECT * FROM `users`"
