<!-- docs/en_US/mariadb_specific_features/partition.md -->
# MariaDB Partitioning

> 📖 Part of [MariaDB-Specific Features](README.md) · [Documentation home](../README.md)

MariaDB supports table partitioning: RANGE, RANGE COLUMNS, LIST, LIST COLUMNS,
HASH, KEY, and their LINEAR variants.

## Expression Layer

```python
from rhosocial.activerecord.backend.expression import Column
from rhosocial.activerecord.backend.expression.statements import PartitionDefinitionExpression
from rhosocial.activerecord.backend.impl.mariadb.expression.operators.partition import (
    MariaDBAddPartitionExpression,
)
from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
    MariaDBPartitionByRange,
    MariaDBPartitionValue,
)
from rhosocial.activerecord.backend.expression.objects import Table

expression = MariaDBPartitionByRange(
    dialect,
    [Column(dialect, "created_at")],
    partitions=[
        PartitionDefinitionExpression(
            dialect, "p2026", less_than=[MariaDBPartitionValue(dialect, "2027-01-01")]
        ),
    ],
)
```

Lifecycle expressions cover `ADD`, `DROP`, `TRUNCATE`, `REORGANIZE`,
`EXCHANGE`, `REMOVE PARTITIONING`, `COALESCE`, and the `ANALYZE` / `CHECK` /
`OPTIMIZE` / `REBUILD` / `REPAIR` maintenance spells.

## Suggestions and Introspection

MariaDB exposes its partition capability through two backend mechanisms:

1. **Backend suggestions** answer *how* each partition operation is spelled in
   MariaDB.  The dialect implements all eight core partition lifecycle
   suggestion protocols; each answer is a tuple of real expression nodes (or
   an explicit `False`/`None` tri-state when the strategy is unsupported).
2. **Introspection** answers *what* the server currently reports, via
   `information_schema.PARTITIONS` (the `MariaDBPartitionQuery` statement
   and the neutral `PartitionState` returned by
   `get_partition_state()`).

```python
from rhosocial.activerecord.backend.suggestion import PartitionRequest
from rhosocial.activerecord.backend.suggestion.protocols import (
    PartitionAddSuggestionSupport,
)
from rhosocial.activerecord.backend.expression import Column
from rhosocial.activerecord.backend.expression.statements import PartitionByRangeClause
from rhosocial.activerecord.base.derivation import partition_suggestion_operations
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

dialect = MariaDBDialect()
assert isinstance(dialect, PartitionAddSuggestionSupport)
strategy = PartitionByRangeClause(dialect, [Column(dialect, "id")])

# One explicit request carries every named field the suggestion may read:
# `table`, `keys`, `definitions`, `names`, `source`, `target`, `cutoff`,
# `count` and `mode`.  Build it with the intent constructor for the verb.
request = PartitionRequest.for_add(
    strategy, table="events", definitions=definitions
)
operations = partition_suggestion_operations(dialect, "add", request)  # doctest: +SKIP
```

Planning, validation and retention policy belong to the application layer.
The backend only supplies the MariaDB statement for each operation, so there
is no backend-specific report, executor or maintenance type to import.

Like other DDL, partition statements are statement-level rather than
transaction-level: MariaDB commits them implicitly.

The request's vocabularies are core enums, not free strings: `strategy` is a
`PartitionStrategy`, `mode` a `PartitionMode`, and every property named in
`requested` (and in a report's `name`) a `PartitionProperty`. Each is a
`str`-Enum, so a historical word still reads as its member. A refusal names
the mechanism a caller still has in `alternatives` with a `PartitionFallback`
kind; the prose that names the concrete path stays in `reason`.

## Subpartitioning

MariaDB supports subpartitioning only with `HASH` and `KEY` (and their
`LINEAR` variants).  `SUBPARTITION BY RANGE` or `LIST` raises
`UnsupportedFeatureError` instead of being silently downgraded.

A build request may carry the same declaration as a `PartitionSubpartition`
(`strategy`, `keys`, `count`, `definitions`); the build suggestion then appends
the backend's own `SUBPARTITION BY` clause to the parent clause. MariaDB's
grammar only accepts one after a `RANGE`/`LIST` (or `RANGE COLUMNS`/`LIST
COLUMNS`) parent, and only on a server that reports subpartitioning, so a
subpartition asked for anywhere else — a `HASH`/`KEY` parent, a withdrawn
capability, or a declaration the clause node cannot render — is an explicit
`False` with a reason rather than a statement the server would reject.

```python
from rhosocial.activerecord.backend.suggestion import (
    PartitionRequest,
    PartitionStrategy,
    PartitionSubpartition,
)

request = PartitionRequest.for_build(
    PartitionStrategy.RANGE,
    keys=["created_at"],
    definitions=definitions,
    subpartition=PartitionSubpartition(
        strategy=PartitionStrategy.HASH,
        keys=["tenant_id"],
        count=2,
    ),
)
```

```python
from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
    MariaDBSubpartitionClause,
    MariaDBSubpartitionStrategy,
)

subpartition_by = MariaDBSubpartitionClause(
    dialect,
    strategy=MariaDBSubpartitionStrategy.HASH,
    expression=Column(dialect, "tenant_id"),
    count=4,
)
```

A partition definition may carry explicit `subpartitions`
(`SubpartitionDefinitionExpression` nodes); those names override the template
for that parent partition. Storage options travel in the definition's `options`
(`PartitionOptionsExpression`) field.
