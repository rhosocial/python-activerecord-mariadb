# MariaDB backend-specific AR migration examples (offline dry-run)

This directory complements the core `docs/examples/ar-migration/` examples.  It shows
the **same migration intent** — partitioning a table — and how MariaDB renders the
SQL differently from the other backends.  Everything runs **fully offline**: no
database, no connection, and no `ctx.apply()`.  A connection-less `MariaDBDialect`
answers the eight backend-suggestion protocols with MariaDB-owned expression nodes,
and the only SQL printed is whatever `expr.to_sql()` renders.

## Hard rules for these scripts

- No hand-built SQL strings — every printed statement comes from `expr.to_sql()`.
- No `ctx.apply()` — we render suggestions only, never execute them.
- No source/contract-test changes — these are new example files only.

## MariaDB-specific contract

- The dialect is built with no arguments: `MariaDBDialect()`.
- Each suggestion takes **one `PartitionRequest`**, built by the matching intent
  constructor: `for_build`, `for_add`, `for_drop`, `for_split`, `for_merge`,
  `for_retention`, `for_table_alter` or `for_table_drop`.  Field names are
  `table`, `keys`, `definitions`, `names`, `source`, `target`, `cutoff`, `count`
  and `mode` — no plain plan dict and no attribute/key aliases.
- `build` takes a **`PartitionStrategy` member** — one of the eight MariaDB
  spellings: `RANGE`, `RANGE COLUMNS`, `LIST`, `LIST COLUMNS`, `HASH`,
  `LINEAR HASH`, `KEY`, `LINEAR KEY`.  The vocabularies of a request
  (`strategy`, `mode`, `requested`) are core str-Enums, so a historical word
  still reads as its member.  An unknown strategy returns `operations is False`.
- `RANGE`/`RANGE COLUMNS` definitions use `less_than`; `LIST`/`LIST COLUMNS` use
  `in_values`; `HASH`/`KEY` use a `count`.
- A `RANGE`/`LIST` build request may carry a `subpartition` declaration
  (`PartitionSubpartition`): its `SUBPARTITION BY` clause is appended to the
  parent clause.  A `HASH`/`KEY` parent, a withdrawn capability, or a
  declaration the clause cannot render returns `operations is False`.
- `table_drop` **requires a table**: it returns a 2-operation chain
  (`REMOVE PARTITIONING` then `DROP TABLE`), or `False` when the request has none.
- `table_alter`: HASH/KEY → `COALESCE PARTITION`; RANGE/LIST → `REMOVE PARTITIONING`.
- `retention` is cutoff-driven: one `DROP PARTITION` per RANGE definition whose
  upper bound is at or below the request's `cutoff`; a missing cutoff, or a
  LIST/HASH strategy, returns `False`.
- `merge` is **always** `False` — MariaDB has no `MERGE PARTITION` DDL
  (`COALESCE PARTITION` is the unrelated HASH/KEY folding operation).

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
| `build / HASH subpartitioned` | unsupported: a HASH parent has no `SUBPARTITION BY` |
| `build / unknown strategy` | explicit unsupported tri-state (`operations is False`) |

### `02_partition_lifecycle.py` — add / drop / retention and table-level changes

| Scenario | What it shows |
|----------|---------------|
| `table_drop / no table` | unsupported (`operations is False`: no target table) |
| `table_drop / with table` | 2-op chain: `REMOVE PARTITIONING` → `DROP TABLE` |
| `table_alter / HASH → COALESCE` | `ALTER TABLE ... COALESCE PARTITION` |
| `table_alter / RANGE → REMOVE` | `ALTER TABLE ... REMOVE PARTITIONING` |
| `add / RANGE` | `ALTER TABLE ... ADD PARTITION` |
| `drop / explicit names` | `ALTER TABLE ... DROP PARTITION` (named in the request) |
| `drop / names from definitions` | `DROP PARTITION` (names read from definitions) |
| `split / RANGE` | `ALTER TABLE ... REORGANIZE PARTITION ... INTO` |
| `merge / RANGE` | always unsupported (`operations is False`) |
| `retention / RANGE` | one `DROP PARTITION` per definition older than the cutoff |
| `retention / LIST` | unsupported (`operations is False`) |
| `{add,drop,split,table_alter} / unknown strategy` | explicit unsupported tri-state |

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
