# src/rhosocial/activerecord/backend/impl/mariadb/explain/types.py
"""
MariaDB-specific EXPLAIN result types.

MariaDB's default tabular EXPLAIN output has 12 fixed columns:
  id, select_type, table, partitions, type, possible_keys,
  key, key_len, ref, rows, filtered, Extra

MariaDB 10.6+ supports EXPLAIN FORMAT=JSON/TRADITIONAL and
ANALYZE FORMAT=JSON/TRADITIONAL; ANALYZE executes the statement.

``FORMAT=JSON`` and the plain text form of ``ANALYZE`` answer the whole plan
in one text cell rather than one row per plan row. Such a plan is kept
verbatim in ``raw_rows`` and its shape is reported through ``plan_format``;
it is not parsed (see :class:`MariaDBExplainResult`).
"""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from rhosocial.activerecord.backend.errors import OperationalError
from rhosocial.activerecord.backend.explain.types import BaseExplainResult
from rhosocial.activerecord.backend.explain.usage import IndexUsage

#: The shape of the plan the server returned.
#:
#: ``"tabular"``: one dict per plan row, parsed into :class:`MariaDBExplainRow`.
#: ``"json"``: one ``{``-shaped text cell, kept raw and **not** structurally
#: analysed. ``"tree"``: one text cell that is not JSON (``ANALYZE`` without
#: ``FORMAT=JSON``), also kept raw and not analysed.
MariaDBExplainPlanFormat = Literal["tabular", "json", "tree"]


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
    """MariaDB EXPLAIN result.

    The default ``EXPLAIN`` and ``FORMAT=TRADITIONAL`` answer one dict per
    plan row, which becomes ``rows`` (``plan_format = "tabular"``).

    ``FORMAT=JSON`` and the plain text form of ``ANALYZE`` answer the whole
    plan in **one** text cell named ``EXPLAIN`` or ``ANALYZE`` instead. That
    text is preserved lossless in ``raw_rows``, its shape is reported through
    ``plan_format`` (``"json"`` when it starts with ``{``, otherwise
    ``"tree"``), and ``rows`` stays empty.

    A JSON plan is currently **not** structurally analysed: MariaDB documents
    its JSON output as different from MySQL's and not defined, so it needs its
    own model rather than a borrowed one. ``rows`` being empty therefore makes
    :meth:`analyze_index_usage` answer ``IndexUsage.UNKNOWN`` -- that ``unknown``
    is the deliberate admission that the backend cannot classify this plan, not
    a guessed verdict about index usage.

    Contains index-usage analysis helpers that share the SQLite vocabulary
    (:class:`~rhosocial.activerecord.backend.explain.usage.IndexUsage`) for a
    consistent cross-backend API.
    """

    rows: List[MariaDBExplainRow] = Field(default_factory=list)
    plan_format: MariaDBExplainPlanFormat = Field(
        default="tabular",
        description=(
            "Shape of the plan the server returned. 'tabular' rows are parsed "
            "into ``rows``; 'json' and 'tree' plans are single text cells kept "
            "raw in ``raw_rows`` with ``rows`` empty and no structural analysis."
        ),
    )

    # ------------------------------------------------------------------
    # Plan shape detection
    # ------------------------------------------------------------------

    @classmethod
    def from_raw_rows(
        cls,
        raw_rows: List[Dict[str, Any]],
        sql: str,
        duration: float,
    ) -> "MariaDBExplainResult":
        """Create the result from the rows the driver returned.

        A text-shaped plan is recognised by its exact shape: exactly one row
        holding exactly one key, named case-insensitively ``EXPLAIN`` or
        ``ANALYZE``, whose value is a ``str``. Anything else is the tabular
        output and is parsed into :class:`MariaDBExplainRow` as before --
        note that this includes a JSON-formatted request the server answered
        with ordinary tabular rows, which is reported as ``"tabular"``.

        Recognition is necessary because feeding the text cell to
        :class:`MariaDBExplainRow` silently discards the unknown key: ``rows``
        would be empty and the result would claim there was no plan at all.

        Raises:
            OperationalError: when the SQL asked for ``FORMAT=JSON`` and the
                text cell does not start with ``{``. The server promised a
                JSON plan and answered with something else, so the plan is
                refused instead of being guessed at.
        """
        plan_cell: Optional[str] = None
        plan_text: Optional[str] = None
        if len(raw_rows) == 1 and len(raw_rows[0]) == 1:
            ((key, value),) = raw_rows[0].items()
            if (
                isinstance(key, str)
                and key.upper() in ("EXPLAIN", "ANALYZE")
                and isinstance(value, str)
            ):
                plan_cell = key.upper()
                plan_text = value

        if plan_text is None:
            rows = [MariaDBExplainRow(**row) for row in raw_rows]
            return cls(raw_rows=raw_rows, sql=sql, duration=duration, rows=rows)

        trimmed = plan_text.strip()
        asked_for_json = "FORMAT=JSON" in "".join(sql.split()).upper()
        if asked_for_json and not trimmed.startswith("{"):
            raise OperationalError(
                "The server answered an EXPLAIN FORMAT=JSON request with a single "
                f"{plan_cell} text cell that is not JSON: the trimmed text does not "
                "start with '{'. FORMAT=JSON asked for a JSON plan, so this breaks the "
                "server's output contract; the plan is refused rather than guessed."
            )

        plan_format: MariaDBExplainPlanFormat = (
            "json" if trimmed.startswith("{") else "tree"
        )
        return cls(
            raw_rows=raw_rows,
            sql=sql,
            duration=duration,
            rows=[],
            plan_format=plan_format,
        )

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
