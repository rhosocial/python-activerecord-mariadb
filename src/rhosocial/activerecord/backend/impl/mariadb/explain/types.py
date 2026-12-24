# src/rhosocial/activerecord/backend/impl/mariadb/explain/types.py
"""
MariaDB-specific EXPLAIN result types.

MariaDB's default tabular EXPLAIN output has 12 fixed columns:
  id, select_type, table, partitions, type, possible_keys,
  key, key_len, ref, rows, filtered, Extra

MariaDB 10.6+ supports EXPLAIN FORMAT=JSON/TRADITIONAL and
ANALYZE FORMAT=JSON/TRADITIONAL; ANALYZE executes the statement.
"""

from typing import List, Optional

from pydantic import BaseModel, Field

from rhosocial.activerecord.backend.explain.types import BaseExplainResult
from rhosocial.activerecord.backend.explain.usage import IndexUsage


class MariaDBExplainRow(BaseModel):
    """One row from MariaDB's default tabular EXPLAIN output.

    Column semantics:
    - id           : SELECT identifier (query block number)
    - select_type  : Query type (SIMPLE, PRIMARY, SUBQUERY, DERIVED, ...)
    - table        : Table name or alias
    - partitions   : Matching partitions (NULL if not partitioned)
    - type         : Join/access type (ALL, index, range, ref, eq_ref, const, ...)
    - possible_keys: Indexes that *could* be used
    - key          : Index actually chosen by the optimizer
    - key_len      : Bytes used from the chosen index
    - ref          : Column(s) or constants compared against the index key
    - rows         : Estimated number of rows to examine
    - filtered     : Estimated percentage of rows to survive WHERE conditions
    - extra        : Additional information (e.g. "Using index", "Using filesort")
    """

    id: Optional[int] = None
    select_type: Optional[str] = None
    table: Optional[str] = None
    partitions: Optional[str] = None
    type: Optional[str] = None
    possible_keys: Optional[str] = None
    key: Optional[str] = None
    key_len: Optional[str] = None
    ref: Optional[str] = None
    rows: Optional[int] = None
    filtered: Optional[float] = None
    extra: Optional[str] = Field(None, alias="Extra")

    model_config = {"populate_by_name": True}


class MariaDBExplainResult(BaseExplainResult):
    """MariaDB EXPLAIN result (default tabular format).

    Contains index-usage analysis helpers that share the SQLite vocabulary
    (:class:`~rhosocial.activerecord.backend.explain.usage.IndexUsage`) for a
    consistent cross-backend API.
    """

    rows: List[MariaDBExplainRow] = Field(default_factory=list)

    # ------------------------------------------------------------------
    # Index-usage analysis
    # ------------------------------------------------------------------

    @staticmethod
    def analyze_row_index_usage(row: MariaDBExplainRow) -> IndexUsage:
        """Classify the index usage of one EXPLAIN row.

        Rules (``type`` and ``key`` are compared case-insensitively):

        * missing or blank ``type`` → ``IndexUsage.UNKNOWN``
        * ``type == "ALL"`` → ``IndexUsage.FULL_SCAN``
        * ``extra`` is split on ``;`` into trimmed, case-insensitive tokens:
          ``Using index`` and ``Using index for group-by`` are covering
          tokens.  ``Using index for group-by`` is a loose index scan that
          retrieves all columns of a ``GROUP BY`` or ``DISTINCT`` query
          without extra table disk access, so it counts as covering.
          ``Using index condition`` (Index Condition Pushdown, still reads
          full rows) and ``Using index for skip scan`` are lookups unless a
          covering token is also present.  ``Using where``, ``Using
          filesort``, ``Using temporary`` and ``Using MRR`` do not affect
          coverage.
        * ``type == "index_merge"`` normally reports ``key`` as ``NULL``; it
          is an index access (``Using union(...)``, ``Using intersect(...)``,
          ``Using sort_union(...)``) and is a lookup unless a covering token
          is present.
        * for InnoDB tables (MariaDB's default storage engine), ``type ==
          "index"`` with ``key == "PRIMARY"`` is covering even when ``Using
          index`` is absent: a user-defined primary key is the clustered
          index, which contains all table columns.  Non-InnoDB tables are
          not clustered and can still need a row lookup with this access
          type.
        * otherwise a row without a chosen ``key`` → ``IndexUsage.FULL_SCAN``
          and a row with a ``key`` → ``IndexUsage.INDEX_WITH_LOOKUP``.

        Returns the shared :class:`IndexUsage` member that matches:
        ``IndexUsage.FULL_SCAN``, ``IndexUsage.INDEX_WITH_LOOKUP``,
        ``IndexUsage.COVERING_INDEX``, or ``IndexUsage.UNKNOWN``.
        """
        if row.type is None or not row.type.strip():
            return IndexUsage.UNKNOWN

        access_type = row.type.strip().upper()

        if access_type == "ALL":
            return IndexUsage.FULL_SCAN

        extra_tokens = {
            token.strip().lower()
            for token in (row.extra or "").split(";")
            if token.strip()
        }
        covering_tokens = {"using index", "using index for group-by"}
        has_covering_token = bool(extra_tokens & covering_tokens)

        index_merge_prefixes = ("using union", "using intersect", "using sort_union")
        has_index_merge_token = any(
            token == prefix or token.startswith(prefix + "(")
            for token in extra_tokens
            for prefix in index_merge_prefixes
        )
        is_index_merge = access_type == "INDEX_MERGE" or has_index_merge_token

        key = row.key.strip() if row.key else None

        if has_covering_token and (key or is_index_merge):
            return IndexUsage.COVERING_INDEX

        if not key:
            if is_index_merge:
                return IndexUsage.INDEX_WITH_LOOKUP
            return IndexUsage.FULL_SCAN

        if access_type == "INDEX" and key.upper() == "PRIMARY":
            return IndexUsage.COVERING_INDEX

        return IndexUsage.INDEX_WITH_LOOKUP

    def analyze_index_usage(self) -> IndexUsage:
        """Analyse index usage from the tabular EXPLAIN output.

        Each row carrying a ``type`` is classified independently with
        :meth:`analyze_row_index_usage`; rows without a ``type`` are ignored.
        Joins and subqueries produce multiple rows, so the result is
        aggregated deterministically over all meaningful rows:

        * no meaningful rows → ``IndexUsage.UNKNOWN``
        * any row is a full table scan → ``IndexUsage.FULL_SCAN``
        * else any row needs a table lookup → ``IndexUsage.INDEX_WITH_LOOKUP``
        * else every meaningful row is covered by an index →
          ``IndexUsage.COVERING_INDEX``

        The aggregation is worst-case-first: ``IndexUsage.FULL_SCAN``
        describes the plan when any joined table is fully scanned, and
        ``IndexUsage.COVERING_INDEX`` requires every meaningful row to be
        covered.

        Returns the shared :class:`IndexUsage` member that matches:
        ``IndexUsage.FULL_SCAN``, ``IndexUsage.INDEX_WITH_LOOKUP``,
        ``IndexUsage.COVERING_INDEX``, or ``IndexUsage.UNKNOWN``.
        """
        usages = {
            self.analyze_row_index_usage(row)
            for row in self.rows
        }
        usages.discard(IndexUsage.UNKNOWN)

        if not usages:
            return IndexUsage.UNKNOWN
        if IndexUsage.FULL_SCAN in usages:
            return IndexUsage.FULL_SCAN
        if IndexUsage.INDEX_WITH_LOOKUP in usages:
            return IndexUsage.INDEX_WITH_LOOKUP
        return IndexUsage.COVERING_INDEX

    @property
    def is_full_scan(self) -> bool:
        """``True`` when any meaningful row is a full table scan."""
        return self.analyze_index_usage().is_full_scan

    @property
    def is_index_used(self) -> bool:
        """``True`` when the plan uses an index without any full scan."""
        return self.analyze_index_usage().is_index_used

    @property
    def is_covering_index(self) -> bool:
        """``True`` when every meaningful row is covered by an index."""
        return self.analyze_index_usage().is_covering_index


class MariaDBExplainJsonResult(BaseExplainResult):
    """MariaDB EXPLAIN FORMAT=JSON result.

    MariaDB 10.6+ supports EXPLAIN FORMAT=JSON which provides
    detailed query execution plan in JSON format.
    """

    json_data: dict = Field(default_factory=dict)

    # JSON 格式的详细分析可以通过 json_data 进行


class MariaDBExplainAnalyzeResult(BaseExplainResult):
    """MariaDB ``ANALYZE`` result.

    MariaDB 10.6+ executes the query with ``ANALYZE`` and reports real
    timing and row counts alongside the plan.
    """

    raw_output: str = ""
    json_data: Optional[dict] = None
