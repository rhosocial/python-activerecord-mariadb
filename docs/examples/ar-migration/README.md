# MariaDB backend-specific AR migration examples (offline dry-run)

This directory complements the core `docs/examples/ar-migration/` examples.  It shows
the **same migration intent** — partitioning a table — and how MariaDB renders the
SQL differently from the other backends.  Everything runs **fully offline**: no
database, no connection, and no `ctx.apply()`.  A connection-less `MariaDBDialect`
answers the partition suggestion protocols it implements with MariaDB-owned
expression nodes, and the only SQL printed is whatever `expr.to_sql()` renders.

## Hard rules for these scripts

- No hand-built SQL strings — every printed statement comes from `expr.to_sql()`.
- No `ctx.apply()` — we render suggestions only, never execute them.
- No source/contract-test changes — these are new example files only.

## MariaDB-specific contract

- The dialect is built with no arguments: `MariaDBDialect()`.
- **One operation, one request class**: `PartitionBuildRequest`,
  `PartitionAddRequest`, `PartitionDropRequest`, `PartitionSplitRequest`,
  `PartitionRetentionRequest`, `PartitionTableDropRequest`,
  `PartitionRemovePartitioningRequest`, `PartitionCoalesceRequest`, ...  Each
  declares only the fields its operation reads (`table`, `keys`, `definitions`,
  `names`, `source`, `target`, `cutoff`, `count`) and reports through the same
  five-field frozen value class.
- Every request takes a **`PartitionStrategy` member** first — one of the eight
  MariaDB spellings: `RANGE`, `RANGE COLUMNS`, `LIST`, `LIST COLUMNS`, `HASH`,
  `LINEAR HASH`, `KEY`, `LINEAR KEY`.  The vocabularies (`strategy`,
  `requested`) are core str-Enums, so a historical word still reads as its
  member.  An unknown strategy is an explicit refusal.
- `RANGE`/`RANGE COLUMNS` definitions use `less_than`; `LIST`/`LIST COLUMNS` use
  `in_values`; `HASH`/`KEY` use a `count`.
- A `RANGE`/`LIST` build request may carry a `subpartition` declaration
  (`PartitionSubpartition`): its `SUBPARTITION BY` clause is appended to the
  parent clause.  A `HASH`/`KEY` parent, a withdrawn capability, or a
  declaration the clause cannot render is an explicit refusal.
- `table_drop` **requires a `Table` reference**: it returns a 2-operation chain
  (`REMOVE PARTITIONING` then `DROP TABLE`), or a refusal when the request has none.
- `remove_partitioning` and `coalesce` are separate operations:
  `ALTER TABLE ... REMOVE PARTITIONING` and `ALTER TABLE ... COALESCE PARTITION`.
- `retention` is cutoff-driven: one `DROP PARTITION` per RANGE definition whose
  upper bound is at or below the request's `cutoff`; a missing cutoff, or a
  LIST/HASH strategy, is a refusal.
- `merge` is a **structural skip** — MariaDB does not implement the protocol
  (there is no `MERGE PARTITION` DDL; `COALESCE PARTITION` is the unrelated
  HASH/KEY folding operation).

## Scripts and scenarios

### `01_partition_build.py` — build (CREATE TABLE partition clause)

| Scenario | What it shows |
|----------|---------------|
| `build / RANGE` | `PARTITION BY RANGE` with `less_than` boundaries |
| `build / RANGE COLUMNS` | `PARTITION BY RANGE COLUMNS` on a column key |
| `build / LIST` | `PARTITION BY LIST` with `in_values` boundaries |
| `build / LIST COLUMNS` | `PARTITION BY LIST COLUMNS` |
| `build / HASH` / `LINEAR HASH` | `PARTITION BY HASH` / `LINEAR HASH` with a count |
| `build / KEY` / `LINEAR KEY` | `PARTITION BY KEY` / `LINEAR KEY` with a count |
| `build / RANGE subpartitioned` | `PARTITION BY RANGE` + `SUBPARTITION BY HASH` |
| `build / HASH subpartitioned` | refused: a HASH parent has no `SUBPARTITION BY` |
| `build / unknown strategy` | explicit refusal (no expression, no SQL) |

### `02_partition_lifecycle.py` — add / drop / retention and table-level changes

| Scenario | What it shows |
|----------|---------------|
| `table_drop / no table` | refused: no target table |
| `table_drop / with table` | 2-op chain: `REMOVE PARTITIONING` → `DROP TABLE` |
| `remove_partitioning / RANGE` | `ALTER TABLE ... REMOVE PARTITIONING` |
| `coalesce / HASH` | `ALTER TABLE ... COALESCE PARTITION` |
| `add / RANGE` | `ALTER TABLE ... ADD PARTITION` |
| `drop / explicit names` | `ALTER TABLE ... DROP PARTITION` (named in the request) |
| `split / RANGE` | `ALTER TABLE ... REORGANIZE PARTITION ... INTO` |
| `merge / RANGE` | structural skip: the protocol is not implemented |
| `retention / RANGE` | one `DROP PARTITION` per definition older than the cutoff |
| `retention / LIST` | refused |
| `{add,drop,split} / unknown strategy` | explicit refusal with the operation's alternatives |

## How to run

From the repository root (Python 3.14, dependencies already in `.venv3.14`):

```powershell
$env:PYTHONPATH='src'
.\.venv3.14\Scripts\python.exe docs\examples\ar-migration\01_partition_build.py
.\.venv3.14\Scripts\python.exe docs\examples\ar-migration\02_partition_lifecycle.py
```

Both scripts exit `0` and print only rendered SQL (plus section labels).  They are
examples of the **suggest → render** workflow — the same expression nodes a migration
toolchain would hand to a backend only after an operator reviews the generated SQL.
