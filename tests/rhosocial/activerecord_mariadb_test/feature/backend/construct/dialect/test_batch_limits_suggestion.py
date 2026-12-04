# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/dialect/test_batch_limits_suggestion.py
"""MariaDB has no static batch ceiling, and the suggestion must say so."""

from rhosocial.activerecord.backend.suggestion import BatchLimitsSuggestion
from rhosocial.activerecord.backend.suggestion.protocols import BatchLimitsSuggestionSupport


def test_a_mariadb_batch_reports_no_static_limits(mariadb_dialect):
    """Every dimension is ``None``: the ceiling is a runtime packet size."""
    limits = mariadb_dialect.suggest_batch_limits()

    assert isinstance(limits, BatchLimitsSuggestion)
    assert isinstance(mariadb_dialect, BatchLimitsSuggestionSupport)
    assert limits.max_rows is None
    assert limits.max_parameters is None
    assert limits.default_rows is None


def test_rows_per_batch_answers_none(mariadb_dialect):
    """No row count is invented from a per-statement byte budget."""
    limits = mariadb_dialect.suggest_batch_limits()

    assert limits.rows_per_batch(0) is None
    assert limits.rows_per_batch(7) is None
