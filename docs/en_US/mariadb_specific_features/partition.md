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
   MariaDB.  One operation is one protocol, one method and one frozen value
   class: the dialect implements the protocols it can answer and leaves the
   rest structurally absent.  A value carries either a tuple of real
   expression nodes, an explicit no-action answer, or a refusal whose
   `alternatives` name other `PartitionOperation`s.
2. **Introspection** answers *what* the server currently reports, via
   `information_schema.PARTITIONS` (the `MariaDBPartitionQuery` statement
   and the neutral `PartitionState` returned by
   `get_partition_state()`).

```python
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.suggestion import (
    PartitionAddRequest,
    PartitionStrategy,
    resolve_partition_suggestion,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    PartitionAddSuggestionSupport,
)
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

dialect = MariaDBDialect()
assert isinstance(dialect, PartitionAddSuggestionSupport)

# Each operation has its own request class carrying only the fields it reads.
request = PartitionAddRequest(
    PartitionStrategy.RANGE,
    table=Table(dialect, "events"),
    definitions=definitions,
)
resolution = resolve_partition_suggestion(dialect, request)  # doctest: +SKIP
if resolution.implemented:
    answer = resolution.answer  # PartitionAddSuggestion
    operations = answer.operations_or_none()
```

Planning, validation and retention policy belong to the application layer.
The backend only supplies the MariaDB statement for each operation, so there
is no backend-specific report, executor or maintenance type to import.

Like other DDL, partition statements are statement-level rather than
transaction-level: MariaDB commits them implicitly.

The request's vocabularies are core enums, not free strings: `strategy` is a
`PartitionStrategy`, every property named in `requested` (and in a report's
`name`) a `PartitionProperty`, and a refusal's `alternatives` are
`PartitionOperation` members. Each is a `str`-Enum, so a historical word still
reads as its member. A value states its answer through `status` and `state`
(`SuggestionAnswerStatus` / `SuggestionValueState`); the prose behind a
property that could not be honoured stays in its `property_reports` entry.

## Table lifecycle plans: CREATE and DROP

`suggest_create_table(CreateTableRequest(...))` and
`suggest_drop_table(DropTableRequest(...))` return an ordered plan alongside
the flat statement chain:

| Field | Meaning |
|-------|---------|
| `steps` | Ordered `TableStep`s: a `role` (`TableStepRole`), an optional `statement` (real expression, or `None` when the consumer materialises the role) and an optional `target` naming the object addressed |
| `failure_policy` | `atomic` only where DDL joins the transaction; `stop_and_report` for a multi-step chain that cannot roll back; `single_statement` for one step |
| `advisories` | `non_transactional_chain`, `external_interference`, `no_success_guarantee` -- warnings, never a refusal |
| `alternatives` / `reason` | Where a refusal or limit points instead |
| `sequence_dispositions` | Per named sequence: `dropped_with_table`, `kept` or `external_owner` |
| `transactional_ddl` | MariaDB's answer is always `False`: DDL commits implicitly |

MariaDB inlines indexes, comments, foreign keys and the partition clause in
CREATE TABLE, so the declaration itself is one `table` step: there is no
`partition_child` step and foreign keys are last inside the statement, not a
`constraint` step after it. A bare table reference keeps the historical
answer: `steps` is empty and the flat `statements` chain is the whole answer;
`inline` is the stronger claim that the plan is exactly one `table` step.
What MariaDB does add is the generated-key prelude:
when a column's key comes from a `SEQUENCE` (10.3+), the plan starts with a
`generated_key_object` step before the table. The caller names the sequence,
so the step's statement is `None` until it does; `suggest_generated_key`
returns the plan (`create=True`, `owned_by`) that names it. `AUTO_INCREMENT`
needs no pre-step.

DROP TABLE is the reverse order: `dependent_constraint` steps for inbound
foreign keys (each an `ALTER TABLE ... DROP CONSTRAINT` where the version has
the grammar; before 10.2.1 the step keeps its target but carries no SQL),
then `table`, then `sequence` steps for sequences the caller marked external.
`DROP SEQUENCE` exists from 10.3, so below that the sequence step is named
without a statement the server would reject. `sequence_dispositions` says what
the engine does with each sequence: MariaDB does **not** drop a table-owned
sequence with the table, so an owned sequence is `kept` (it needs its own
drop), and an external one is `external_owner`.

DDL autocommits, so a multi-step chain is `stop_and_report` with all three
advisories: it is still returned and still executable, but a later failure
leaves the earlier steps applied.

```python
from rhosocial.activerecord.backend.suggestion import DropTableRequest

answer = dialect.suggest_drop_table(
    DropTableRequest(
        table=Table(dialect, "orders"),
        inbound_foreign_keys=("order_items.order_id",),
        owned_sequences=("orders_id_seq",),
        external_sequences=("orders_audit_seq",),
    )
)
# [roles] dependent_constraint, table, sequence
# [policy] stop_and_report; advisories include NON_TRANSACTIONAL_CHAIN
# [dispositions] orders_id_seq: kept, orders_audit_seq: external_owner
```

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
    PartitionBuildRequest,
    PartitionStrategy,
    PartitionSubpartition,
)

request = PartitionBuildRequest(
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
