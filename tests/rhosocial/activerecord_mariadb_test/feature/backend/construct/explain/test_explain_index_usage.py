# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/explain/test_explain_index_usage.py
"""Pure unit tests for MariaDBExplainResult.analyze_index_usage().

No database or network is used: rows are constructed directly so every
EXPLAIN Extra token spelling and multi-row aggregation rule can be pinned.
"""

import pytest

from rhosocial.activerecord.backend.impl.mariadb.explain import (
    IndexUsage,
    MariaDBExplainResult,
    MariaDBExplainRow,
)


def _result(*rows):
    return MariaDBExplainResult(
        rows=list(rows),
        raw_rows=[],
        sql="EXPLAIN SELECT 1",
        duration=0.0,
    )


class TestRowIndexUsage:
    def test_missing_type_is_unknown(self):
        row = MariaDBExplainRow(id=1, type=None, key="idx_status")
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "unknown"

    def test_blank_type_is_unknown(self):
        row = MariaDBExplainRow(id=1, type="  ", key="idx_status")
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "unknown"

    def test_type_all_is_full_scan(self):
        row = MariaDBExplainRow(type="ALL", key=None)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "full_scan"

    def test_type_all_is_case_insensitive(self):
        row = MariaDBExplainRow(type="all", key=None, extra="Using where")
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "full_scan"

    def test_key_none_non_all_is_full_scan(self):
        row = MariaDBExplainRow(type="ref", key=None, extra="Using where")
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "full_scan"

    def test_using_index_is_covering(self):
        row = MariaDBExplainRow(type="ref", key="idx_cov", extra="Using index")
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    def test_using_where_and_using_index_is_covering(self):
        row = MariaDBExplainRow(
            type="ref", key="idx_cov", extra="Using where; Using index"
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    def test_extra_tokens_are_trimmed_and_case_insensitive(self):
        row = MariaDBExplainRow(
            type="REF", key="idx_cov", extra="  using WHERE ;  USING index "
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    def test_using_index_condition_is_lookup(self):
        row = MariaDBExplainRow(
            type="ref", key="idx_status", extra="Using index condition"
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_using_index_condition_with_using_where_is_lookup(self):
        row = MariaDBExplainRow(
            type="ref", key="idx_status", extra="Using where; Using index condition"
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_using_index_condition_with_covering_token_is_covering(self):
        row = MariaDBExplainRow(
            type="ref",
            key="idx_cov",
            extra="Using index condition; Using index",
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    def test_using_index_for_skip_scan_is_lookup(self):
        row = MariaDBExplainRow(
            type="range", key="idx_status", extra="Using index for skip scan"
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_using_index_for_group_by_is_covering(self):
        row = MariaDBExplainRow(
            type="range", key="idx_status", extra="Using index for group-by"
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    @pytest.mark.parametrize(
        "extra",
        [
            "Using where",
            "Using filesort",
            "Using temporary",
            "Using MRR",
            "Using where; Using filesort; Using temporary; Using MRR",
        ],
    )
    def test_other_extra_tokens_do_not_make_covering(self, extra):
        row = MariaDBExplainRow(type="ref", key="idx_status", extra=extra)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    @pytest.mark.parametrize(
        "extra",
        [
            "Using union(idx_a,idx_b)",
            "Using intersect(idx_a,idx_b)",
            "Using sort_union(idx_a,idx_b)",
            "using UNION(idx_a,idx_b); Using where",
        ],
    )
    def test_index_merge_with_null_key_is_lookup(self, extra):
        row = MariaDBExplainRow(type="index_merge", key=None, extra=extra)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_index_merge_with_covering_token_is_covering(self):
        row = MariaDBExplainRow(
            type="INDEX_MERGE",
            key=None,
            extra="Using union(idx_a,idx_b); Using index",
        )
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    def test_index_merge_without_extra_is_lookup(self):
        row = MariaDBExplainRow(type="index_merge", key=None, extra=None)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_index_primary_is_covering_without_using_index(self):
        row = MariaDBExplainRow(type="index", key="PRIMARY", extra=None)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    def test_index_primary_check_is_case_insensitive(self):
        row = MariaDBExplainRow(type="INDEX", key="primary", extra="Using where")
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "covering_index"

    def test_ref_primary_is_not_covering(self):
        row = MariaDBExplainRow(type="ref", key="PRIMARY", extra=None)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_index_other_key_is_lookup(self):
        row = MariaDBExplainRow(type="index", key="idx_status", extra=None)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_extra_none_is_lookup(self):
        row = MariaDBExplainRow(type="ref", key="idx_status", extra=None)
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"

    def test_extra_empty_is_lookup(self):
        row = MariaDBExplainRow(type="ref", key="idx_status", extra="")
        assert MariaDBExplainResult.analyze_row_index_usage(row) == "index_with_lookup"


class TestMultiRowAggregation:
    def test_empty_rows_is_unknown(self):
        assert _result().analyze_index_usage() == "unknown"

    def test_only_rows_without_type_is_unknown(self):
        result = _result(
            MariaDBExplainRow(type=None, key="idx_a"),
            MariaDBExplainRow(type="  ", key="idx_a"),
        )
        assert result.analyze_index_usage() == "unknown"

    def test_ignores_rows_without_type(self):
        result = _result(
            MariaDBExplainRow(type=None, key=None),
            MariaDBExplainRow(type="ref", key="idx_cov", extra="Using index"),
        )
        assert result.analyze_index_usage() == "covering_index"

    def test_join_with_covering_and_lookup_is_lookup(self):
        result = _result(
            MariaDBExplainRow(
                table="orders", type="ref", key="idx_cov", extra="Using index"
            ),
            MariaDBExplainRow(
                table="items", type="ref", key="idx_item", extra="Using where"
            ),
        )
        assert result.analyze_index_usage() == "index_with_lookup"

    def test_join_with_full_scan_and_lookup_is_full_scan(self):
        result = _result(
            MariaDBExplainRow(
                table="items", type="ref", key="idx_item", extra="Using where"
            ),
            MariaDBExplainRow(table="orders", type="ALL", key=None),
        )
        assert result.analyze_index_usage() == "full_scan"

    def test_join_with_full_scan_and_covering_is_full_scan(self):
        result = _result(
            MariaDBExplainRow(table="orders", type="ALL", key=None),
            MariaDBExplainRow(table="items", type="index", key="PRIMARY", extra=None),
        )
        assert result.analyze_index_usage() == "full_scan"

    def test_join_with_only_covering_rows_is_covering(self):
        result = _result(
            MariaDBExplainRow(
                table="orders", type="ref", key="idx_cov", extra="Using index"
            ),
            MariaDBExplainRow(table="items", type="index", key="PRIMARY", extra=None),
        )
        assert result.analyze_index_usage() == "covering_index"

    def test_join_with_index_merge_and_covering_is_lookup(self):
        result = _result(
            MariaDBExplainRow(type="ref", key="idx_cov", extra="Using index"),
            MariaDBExplainRow(
                type="index_merge", key=None, extra="Using union(idx_a,idx_b)"
            ),
        )
        assert result.analyze_index_usage() == "index_with_lookup"

    def test_properties_follow_aggregated_result(self):
        covering = _result(
            MariaDBExplainRow(
                type="ref", key="idx_cov", extra="Using where; Using index"
            )
        )
        assert covering.is_covering_index is True
        assert covering.is_index_used is True
        assert covering.is_full_scan is False

        lookup = _result(
            MariaDBExplainRow(type="ref", key="idx_cov", extra="Using index"),
            MariaDBExplainRow(
                type="ref", key="idx_item", extra="Using index condition"
            ),
        )
        assert lookup.is_covering_index is False
        assert lookup.is_index_used is True
        assert lookup.is_full_scan is False

        full_scan = _result(
            MariaDBExplainRow(type="ref", key="idx_cov", extra="Using index"),
            MariaDBExplainRow(type="ALL", key=None),
        )
        assert full_scan.is_full_scan is True
        assert full_scan.is_index_used is False
        assert full_scan.is_covering_index is False


class TestSharedIndexUsageVocabulary:
    """The verdicts are members of the shared cross-backend enum."""

    def test_row_classifier_returns_an_enum_member(self):
        row = MariaDBExplainRow(type="index", key="PRIMARY", extra=None)
        assert (
            MariaDBExplainResult.analyze_row_index_usage(row)
            is IndexUsage.COVERING_INDEX
        )

    def test_aggregated_result_returns_an_enum_member(self):
        result = _result(MariaDBExplainRow(type="ALL", key=None))
        assert result.analyze_index_usage() is IndexUsage.FULL_SCAN
        assert isinstance(result.analyze_index_usage(), IndexUsage)

    def test_covering_index_speaks_the_legacy_string(self):
        assert IndexUsage.COVERING_INDEX == "covering_index"
        assert str(IndexUsage.COVERING_INDEX) == "covering_index"
