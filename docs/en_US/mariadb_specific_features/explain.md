<!-- docs/en_US/mariadb_specific_features/explain.md -->
# EXPLAIN

EXPLAIN reports the plan MariaDB's optimiser chose for a statement. The backend
returns typed rows rather than raw tuples, and supports both the tabular and the
JSON/ANALYZE forms where the server version allows.

## Basic EXPLAIN

```python
from rhosocial.activerecord.backend.expression import QueryStatement

stmt = QueryStatement(
    dialect=dialect,
    select=[Column(dialect, "*")],
    from_=Table(dialect, "orders"),
    where=WhereClause(
        dialect,
        condition=ComparisonPredicate(dialect, "=", Column(dialect, "status"), Parameter(dialect, "paid")),
    ),
)
result = backend.explain(stmt)
for row in result.rows:
    print(row.select_type, row.table, row.type, row.possible_keys, row.key, row.rows)
```

`MariaDBExplainRow` carries the familiar columns (`id`, `select_type`, `table`,
`type`, `possible_keys`, `key`, `key_len`, `ref`, `rows`, `filtered`, `Extra`).
`MariaDBExplainResult` wraps the rows; the JSON shape is
`MariaDBExplainJsonResult` and the `ANALYZE FORMAT=JSON` shape is
`MariaDBExplainAnalyzeResult`.

## Reading the key columns

| Column | Meaning |
|--------|---------|
| `type` | Access method — `system` / `const` / `ref` / `range` / `index` / `ALL`; `ALL` means a full scan |
| `possible_keys` | Indexes the optimiser considered |
| `key` | The index actually chosen |
| `rows` | Estimated rows to examine |
| `Extra` | Notes such as `Using index`, `Using filesort`, `Using temporary` |

A `type` of `ALL` on a large table, or `Using filesort` / `Using temporary` on a
hot query, is the usual signal to revisit an index (see
[Indexing](indexing.md)).

## Index usage analysis

`MariaDBExplainResult.analyze_index_usage()` classifies the plan as a member of
the shared `IndexUsage` enum — `IndexUsage.FULL_SCAN`,
`IndexUsage.INDEX_WITH_LOOKUP`, `IndexUsage.COVERING_INDEX`, or
`IndexUsage.UNKNOWN` — with the convenience properties `is_full_scan`,
`is_index_used`, and `is_covering_index`. Each row can also be classified on its
own with `MariaDBExplainResult.analyze_row_index_usage(row)`. The enum inherits
from `str`, so the historical literals (`"full_scan"` etc.) still compare equal
and `print(usage)` prints the lowercase word.

`Extra` is split on `;` into trimmed, case-insensitive tokens and matched
exactly, never as substrings:

| Condition | Row result |
|-----------|------------|
| `type` is missing or blank | `"unknown"` |
| `type == "ALL"` | `"full_scan"` |
| `type == "index_merge"` (normally `key` is `NULL`; Extra has `Using union(...)`, `Using intersect(...)`, or `Using sort_union(...)`) | `"index_with_lookup"` unless a covering token is present |
| `key` is `None` (non-`ALL`, non-`index_merge`) | `"full_scan"` |
| Extra has exact token `Using index` or `Using index for group-by` (and `key` is set) | `"covering_index"` |
| `type == "index"` and `key == "PRIMARY"` (InnoDB user-defined clustered index, even without `Using index`) | `"covering_index"` |
| `key` is set, no covering condition above | `"index_with_lookup"` |

`Using index for group-by` is a loose index scan that retrieves all columns of a
`GROUP BY` or `DISTINCT` query without extra table disk access, so it counts as
covering. `Using index condition` (Index Condition Pushdown) and `Using index
for skip scan` still read full rows and are lookups unless a covering token is
also present. `Using where`, `Using filesort`, `Using temporary`, and `Using MRR`
do not change covering-ness. The `type == "index"` + `key == "PRIMARY"` rule
assumes InnoDB, MariaDB's default storage engine, where `PRIMARY` is the
clustered index; non-InnoDB engines may still need a row lookup there.

Joins and subqueries produce multiple rows; aggregation over rows that carry a
`type` is deterministic and worst-case-first: no meaningful rows → `"unknown"`;
any row `"full_scan"` → `"full_scan"`; else any row `"index_with_lookup"` →
`"index_with_lookup"`; else every meaningful row is covered →
`"covering_index"`.

## FORMAT=JSON and ANALYZE

`EXPLAIN FORMAT=JSON` is available from MariaDB 10.6 (gate
`EXPLAIN_FORMAT`). It exposes cost estimates and plan details the tabular form
does not. For measured rather than estimated figures, run
`ANALYZE FORMAT=JSON <statement>` — it executes the statement, so use it on
read-only or safely repeatable queries.

## Statement-level, not cached

An EXPLAIN is a plan for one statement as parsed against the current schema and
statistics. It is not a historical record; re-run it after index or data
changes. The [introspection](introspection.md) page explains why the backend
does not expose per-index usage counters as a substitute.
