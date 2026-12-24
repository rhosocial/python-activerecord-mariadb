<!-- docs/en_US/mariadb_specific_features/indexing.md -->
# Indexing

Indexes can be declared inline in a `CREATE TABLE`, added later with
`CREATE INDEX`, or inspected from `information_schema.STATISTICS`.

## Inline indexes in CREATE TABLE

```python
from rhosocial.activerecord.backend.expression.statements.ddl_table import IndexDefinition

indexes = [
    IndexDefinition(dialect, name="idx_orders_customer", columns=["customer_id"]),
    IndexDefinition(dialect, name="idx_orders_status", columns=["status", "created_at"]),
]
```

A unique index uses the corresponding unique constraint node; primary keys are
declared as column constraints. The backend renders MariaDB's `KEY` / `UNIQUE
KEY` spelling and quotes identifiers with backticks.

## CREATE INDEX expressions

The backend's `create_index` and `unique_index` DDL expressions render
standalone `CREATE INDEX` / `CREATE UNIQUE INDEX` statements, including index
type and prefix length where applicable. See the DDL chapter and the
[DDL example script](../../examples/chapter_04_ddl/ddl.py).

## Design notes

- **Leftmost prefix** — a composite index `(status, created_at)` serves
  predicates on `status` alone as well as on both columns, but not on
  `created_at` alone.
- **Selectivity** — index columns that narrow rows early; a `BOOLEAN`/tiny-int
  flag alone is usually a poor leading column.
- **Full-text** — use MariaDB's `FULLTEXT` index and the `MATCH ... AGAINST`
  expression family instead of `LIKE '%term%'`; see the
  [dialect](dialect.md) page for the available nodes.
- **JSON** — index a generated column that extracts the JSON path rather than
  the whole document.

## Measuring index use

`information_schema.STATISTICS` reports an index's declaration and an estimated
cardinality — a fact about its shape, **not** a count of how often the optimiser
used it. The introspection probes for per-index/per-table usage counters and
unused-index detection are `False` on this backend (see
[Introspection](introspection.md)); use `EXPLAIN` to see which index a specific
query chooses.

## Index hints

MariaDB accepts old-style index hints after a table reference, which is the
one place they may appear:

```
tbl_name [[AS] alias] [index_hint_list]

index_hint:
    USE|FORCE|IGNORE {INDEX|KEY} [FOR {JOIN|ORDER BY|GROUP BY}] (index_list)

index_list:
    index_name [, index_name] ... | PRIMARY
```

`MariaDBIndexHintedRelationRef` is the table reference that carries the hints;
each hint is a `MariaDBIndexHint`:

```python
from rhosocial.activerecord.backend.expression import Column, QueryStatement
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBIndexHint,
    MariaDBIndexHintedRelationRef,
)

dialect = MariaDBDialect(version=(10, 6, 0))
orders = MariaDBIndexHintedRelationRef(
    dialect,
    Table(dialect, "orders"),
    alias="o",
    index_hints=[
        MariaDBIndexHint("FORCE", "JOIN", ("idx_orders_customer",)),
        MariaDBIndexHint("IGNORE", "ORDER BY", primary_key=True),
    ],
)
print(QueryStatement(dialect, select=[Column(dialect, "id")], from_=orders).to_sql()[0])
# SELECT `id` FROM `orders` AS `o`
#   FORCE INDEX FOR JOIN (`idx_orders_customer`) IGNORE INDEX FOR ORDER BY (PRIMARY)
```

The hints are rendered in the order given, space-separated, after the
`PARTITION` clause and after the alias. `USE` and `FORCE` cannot be mixed in
one list — the server refuses that combination — while `USE` + `IGNORE` and
`FORCE` + `IGNORE` are accepted.

### The `FOR` scope is mandatory here

MariaDB and MySQL read an omitted `FOR` differently: **MariaDB applies a hint
without `FOR` to the `JOIN` scope only** ([USE INDEX][use-index] states "the
default is 'FOR JOIN'"), while MySQL applies it to every scope. The same
statement would therefore mean two different queries depending on which server
ran it. This backend requires `scope` explicitly, has no scope-less or "all
scopes" form, and does not translate one into the other. When an action really
should cover all three scopes, build the three hints:

[use-index]: https://mariadb.com/docs/server/ha-and-performance/optimization-and-tuning/query-optimizations/use-index

```python
MariaDBIndexHint.for_every_scope("FORCE", ["idx_orders_customer"])
# USE/FORCE/IGNORE INDEX FOR JOIN (...), ... FOR ORDER BY (...), ... FOR GROUP BY (...)
```

### PRIMARY, and why the empty list is refused

`PRIMARY` is a keyword inside `index_list`, not an index name, so it is
rendered unquoted and travels as `primary_key=True`; a name spelled `PRIMARY`
in any case is refused rather than quoted — ``` `PRIMARY` ``` would name some
index literally called that. An empty index list with `primary_key=False`
(e.g. `MariaDBIndexHint("USE", "JOIN")`) is refused as well: that spelling is
MySQL's `USE INDEX ()` trick for "use no index", and a node built from it would
read as "no hints collected yet" rather than a request.

### No capability switch

Every MariaDB release this backend supports accepts these forms, so there is
deliberately no `supports_*` switch: it would answer `True` everywhere and tell
a caller nothing. The capability is the formatter's presence — a dialect
without `format_mariadb_index_hinted_relation` refuses the node and names the
missing formatter.

### Index-level optimizer hints are a separate phase

MariaDB 12.1 added index-level optimizer hints in MySQL 8's comment form
(`SELECT /*+ INDEX(t idx) */ ...`). That is a different construct written before
the statement rather than after a table reference, and it is not rendered by
this backend yet. Do not expect `MariaDBIndexHint` to cover it. A statement
carrying both forms has its old-style hints silently ignored by the server.

## Inspecting indexes

```python
for index in backend.introspector.list_indexes("orders"):
    print(index.name, index.non_unique, index.columns)
```

`list_indexes()` covers primary keys and unique keys; foreign keys are reported
by `list_foreign_keys()` and CHECK constraints by `list_constraints()`.
