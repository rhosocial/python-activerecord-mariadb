# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/explain/test_explain_plan_format.py
"""Database-free tests for the EXPLAIN plan-shape guard.

MariaDB answers ``FORMAT=JSON`` and plain ``ANALYZE`` with the whole plan in
one text cell named ``EXPLAIN`` or ``ANALYZE``, not one row per plan row. The
result must keep that text rather than discarding it, and must say honestly
that it did not analyse it: ``plan_format`` names the shape and the verdict is
``IndexUsage.UNKNOWN``.

No database or network is used: the raw rows a driver would return are built
directly, so the detection boundary and the contract check can be pinned.
"""

import pytest

from rhosocial.activerecord.backend.errors import OperationalError
from rhosocial.activerecord.backend.impl.mariadb.backend import (
    AsyncMariaDBBackend,
    MariaDBBackend,
)
from rhosocial.activerecord.backend.impl.mariadb.explain import (
    IndexUsage,
    MariaDBExplainPlanFormat,
    MariaDBExplainResult,
    MariaDBExplainRow,
)

#: A JSON plan as it arrives from the driver: one row, one text cell. Its
#: property names are MariaDB's own and are deliberately not interpreted.
JSON_PLAN = '{"query_block": {"select_id": 1, "cost": 10.5, "rows": 4}}'

#: The text shape of ``ANALYZE`` without ``FORMAT=JSON``: one text cell that
#: does not start with ``{``.
TREE_PLAN = (
    "ANALYZE\n"
    "+- table scan on orders  (cost=10.5 rows=4)\n"
)


def _result(raw_rows, sql="EXPLAIN SELECT 1"):
    """Build a result through the guard, as both backends do."""
    return MariaDBExplainResult.from_raw_rows(raw_rows, sql, 0.0)


def _tabular_row(**overrides):
    row = {
        "id": 1,
        "select_type": "SIMPLE",
        "table": "orders",
        "type": "ALL",
        "possible_keys": None,
        "key": None,
        "rows": 4,
        "filtered": 100.0,
        "Extra": None,
    }
    row.update(overrides)
    return row


class TestTextPlanDetection:
    def test_json_cell_is_named_json_and_not_parsed(self):
        raw_rows = [{"EXPLAIN": JSON_PLAN}]
        result = _result(raw_rows, "EXPLAIN FORMAT=JSON SELECT * FROM orders")

        assert result.plan_format == "json"
        assert result.rows == []
        assert result.raw_rows == raw_rows
        assert result.raw_rows[0]["EXPLAIN"] == JSON_PLAN

    def test_leading_whitespace_before_the_brace_is_still_json(self):
        raw_rows = [{"EXPLAIN": " \n\t" + JSON_PLAN}]
        result = _result(raw_rows, "EXPLAIN FORMAT=JSON SELECT * FROM orders")

        assert result.plan_format == "json"
        assert result.raw_rows == raw_rows

    def test_tree_cell_is_named_tree(self):
        raw_rows = [{"EXPLAIN": TREE_PLAN}]
        result = _result(raw_rows, "ANALYZE SELECT * FROM orders")

        assert result.plan_format == "tree"
        assert result.rows == []
        assert result.raw_rows == raw_rows

    def test_analyze_cell_name_is_recognised(self):
        raw_rows = [{"ANALYZE": JSON_PLAN}]
        result = _result(raw_rows, "ANALYZE FORMAT=JSON SELECT * FROM orders")

        assert result.plan_format == "json"
        assert result.rows == []
        assert result.raw_rows == raw_rows

    def test_plan_cell_name_is_case_insensitive(self):
        raw_rows = [{"explain": JSON_PLAN}]
        result = _result(raw_rows, "EXPLAIN FORMAT=JSON SELECT * FROM orders")

        assert result.plan_format == "json"
        assert result.raw_rows == raw_rows

    def test_text_plan_verdict_is_unknown_by_design(self):
        result = _result(
            [{"EXPLAIN": JSON_PLAN}], "EXPLAIN FORMAT=JSON SELECT * FROM orders"
        )

        assert result.analyze_index_usage() is IndexUsage.UNKNOWN
        assert result.is_full_scan is False
        assert result.is_index_used is False
        assert result.is_covering_index is False

    def test_tree_plan_verdict_is_also_unknown(self):
        result = _result([{"EXPLAIN": TREE_PLAN}], "ANALYZE SELECT * FROM orders")

        assert result.analyze_index_usage() is IndexUsage.UNKNOWN

    def test_plan_format_alias_names_the_three_shapes(self):
        from typing import get_args

        assert get_args(MariaDBExplainPlanFormat) == ("tabular", "json", "tree")


class TestTabularPlanDetection:
    def test_tabular_rows_are_parsed_as_before(self):
        raw_rows = [
            _tabular_row(table="orders"),
            _tabular_row(table="items", type="ref", key="idx_items", Extra="Using where"),
        ]
        result = _result(raw_rows)

        assert result.plan_format == "tabular"
        assert len(result.rows) == 2
        assert all(isinstance(row, MariaDBExplainRow) for row in result.rows)
        assert result.rows[0].table == "orders"
        assert result.rows[1].key == "idx_items"
        assert result.raw_rows == raw_rows
        assert result.analyze_index_usage() is IndexUsage.FULL_SCAN

    def test_empty_raw_rows_stay_tabular(self):
        result = _result([], "EXPLAIN SELECT 1")

        assert result.plan_format == "tabular"
        assert result.rows == []
        assert result.raw_rows == []
        assert result.analyze_index_usage() is IndexUsage.UNKNOWN

    def test_direct_construction_keeps_the_tabular_default(self):
        result = MariaDBExplainResult(
            rows=[MariaDBExplainRow(type="ALL")],
            raw_rows=[],
            sql="EXPLAIN SELECT 1",
            duration=0.0,
        )

        assert result.plan_format == "tabular"

    def test_a_second_key_in_the_single_row_keeps_tabular_construction(self):
        """The guard only claims the exact one-row, one-cell shape."""
        raw_rows = [{"EXPLAIN": JSON_PLAN, "EXTRA": "something"}]
        result = _result(raw_rows, "EXPLAIN FORMAT=JSON SELECT 1")

        assert result.plan_format == "tabular"
        assert len(result.rows) == 1

    def test_a_non_text_cell_keeps_tabular_construction(self):
        raw_rows = [{"EXPLAIN": 123}]
        result = _result(raw_rows, "EXPLAIN FORMAT=JSON SELECT 1")

        assert result.plan_format == "tabular"
        assert len(result.rows) == 1

    def test_a_different_cell_name_keeps_tabular_construction(self):
        raw_rows = [{"QUERY PLAN": JSON_PLAN}]
        result = _result(raw_rows, "EXPLAIN SELECT 1")

        assert result.plan_format == "tabular"
        assert len(result.rows) == 1


class TestJsonRequestContract:
    def test_format_json_with_a_non_json_cell_raises(self):
        with pytest.raises(OperationalError) as raised:
            _result([{"EXPLAIN": TREE_PLAN}], "EXPLAIN FORMAT=JSON SELECT 1")

        message = str(raised.value)
        assert "FORMAT=JSON" in message
        assert "EXPLAIN" in message
        assert "contract" in message

    def test_analyze_format_json_with_a_non_json_cell_raises(self):
        with pytest.raises(OperationalError):
            _result([{"ANALYZE": TREE_PLAN}], "ANALYZE FORMAT=JSON SELECT 1")

    def test_the_format_spelling_tolerates_spaces(self):
        with pytest.raises(OperationalError):
            _result([{"EXPLAIN": TREE_PLAN}], "EXPLAIN FORMAT = JSON SELECT 1")

    def test_the_format_spelling_is_case_insensitive(self):
        with pytest.raises(OperationalError):
            _result([{"EXPLAIN": TREE_PLAN}], "explain format=json select 1")

    def test_format_json_with_a_json_cell_is_accepted(self):
        result = _result([{"EXPLAIN": JSON_PLAN}], "EXPLAIN FORMAT=JSON SELECT 1")

        assert result.plan_format == "json"
        assert result.raw_rows == [{"EXPLAIN": JSON_PLAN}]

    def test_a_tabular_answer_to_format_json_is_reported_as_tabular(self):
        """Nothing is claimed as JSON when the server answered in rows."""
        result = _result([_tabular_row(type="ALL")], "EXPLAIN FORMAT=JSON SELECT 1")

        assert result.plan_format == "tabular"
        assert result.analyze_index_usage() is IndexUsage.FULL_SCAN


class TestBackendsUseTheGuard:
    def test_sync_backend_keeps_a_json_plan_raw(self):
        backend = MariaDBBackend(database="explain_plan_format_db")
        result = backend._parse_explain_result(
            [{"EXPLAIN": JSON_PLAN}], "EXPLAIN FORMAT=JSON SELECT 1", 0.0
        )

        assert isinstance(result, MariaDBExplainResult)
        assert result.plan_format == "json"
        assert result.rows == []
        assert result.raw_rows == [{"EXPLAIN": JSON_PLAN}]
        assert result.analyze_index_usage() is IndexUsage.UNKNOWN

    def test_async_backend_keeps_a_json_plan_raw(self):
        backend = AsyncMariaDBBackend(database="explain_plan_format_db")
        result = backend._parse_explain_result(
            [{"EXPLAIN": JSON_PLAN}], "EXPLAIN FORMAT=JSON SELECT 1", 0.0
        )

        assert isinstance(result, MariaDBExplainResult)
        assert result.plan_format == "json"
        assert result.rows == []
        assert result.raw_rows == [{"EXPLAIN": JSON_PLAN}]
        assert result.analyze_index_usage() is IndexUsage.UNKNOWN

    def test_sync_backend_parses_tabular_rows_unchanged(self):
        backend = MariaDBBackend(database="explain_plan_format_db")
        result = backend._parse_explain_result(
            [_tabular_row(type="ALL")], "EXPLAIN SELECT 1", 0.0
        )

        assert result.plan_format == "tabular"
        assert result.rows[0].type == "ALL"

    def test_async_backend_parses_tabular_rows_unchanged(self):
        backend = AsyncMariaDBBackend(database="explain_plan_format_db")
        result = backend._parse_explain_result(
            [_tabular_row(type="ALL")], "EXPLAIN SELECT 1", 0.0
        )

        assert result.plan_format == "tabular"
        assert result.rows[0].type == "ALL"
