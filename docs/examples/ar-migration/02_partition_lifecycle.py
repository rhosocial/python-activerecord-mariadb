# docs/examples/ar-migration/02_partition_lifecycle.py
"""MariaDB AR migration example: offline dry-run of the partition LIFECYCLE suggestions.

Everything here is offline: a connection-less ``MariaDBDialect`` answers the
lifecycle protocols with MariaDB-owned expression nodes, and the only SQL shown
is what ``expr.to_sql()`` renders.  No hand-built SQL text and no ``ctx.apply()``.

Covered: table_drop, remove_partitioning, coalesce, add, drop, split, retention,
the structural skip of an operation MariaDB does not implement (merge), and the
explicit refusal paths.  One operation is one request class: each call takes the
request for its own operation, carrying only the fields that operation reads.
"""

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    PartitionDefinitionExpression,
)
from rhosocial.activerecord.backend.suggestion import (
    PartitionAddRequest,
    PartitionCoalesceRequest,
    PartitionDropRequest,
    PartitionMergeRequest,
    PartitionRemovePartitioningRequest,
    PartitionRetentionRequest,
    PartitionSplitRequest,
    PartitionStrategy,
    PartitionTableDropRequest,
    SuggestionValueState,
    resolve_partition_suggestion,
)

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
    MariaDBPartitionValue,
)


def render(label, suggestion):
    """Render a suggestion's answer and every expression it carries."""
    print(f"\n=== {label} ===")
    print(f"{suggestion.status.value} / {suggestion.state.value}")
    for report in suggestion.property_reports:
        if not report.honoured:
            print(f"  {report.name.value}: {report.reason}")
    if suggestion.alternatives:
        print(
            "  alternatives: "
            + ", ".join(item.value for item in suggestion.alternatives)
        )
    if suggestion.state is not SuggestionValueState.VALUED:
        return
    for index, expr in enumerate(suggestion.operations, 1):
        sql, params = expr.to_sql()
        print(f"[{index}] {type(expr).__name__}")
        print(sql)
        if params:
            print(f"    params: {params}")


def resolve(label, dialect, request):
    """Show the structural answer: implemented, or a skip with no value."""
    resolution = resolve_partition_suggestion(dialect, request)
    print(f"\n=== {label} ===")
    if not resolution.implemented:
        print("structurally absent: this dialect does not implement the protocol")
        return
    render(label, resolution.answer)


def main():
    dialect = MariaDBDialect()
    events = Table(dialect, "events")
    defs = (
        PartitionDefinitionExpression(
            dialect, "p0", less_than=(MariaDBPartitionValue(dialect, 10),)
        ),
        PartitionDefinitionExpression(
            dialect, "p1", less_than=(MariaDBPartitionValue(dialect, 20),)
        ),
        PartitionDefinitionExpression(
            dialect, "p2", less_than=(MariaDBPartitionValue(dialect, 30),)
        ),
    )
    range_strategy = PartitionStrategy.RANGE

    # table_drop: a Table reference is required; without one the answer is a refusal.
    render(
        "table_drop / no table",
        dialect.suggest_partition_table_drop(PartitionTableDropRequest(range_strategy)),
    )
    render(
        "table_drop / with table",
        dialect.suggest_partition_table_drop(
            PartitionTableDropRequest(range_strategy, table=events)
        ),
    )

    # remove_partitioning keeps the table and its rows.
    render(
        "remove_partitioning / RANGE",
        dialect.suggest_partition_remove_partitioning(
            PartitionRemovePartitioningRequest(range_strategy, table=events)
        ),
    )

    # coalesce shrinks a HASH/KEY scheme by count.
    render(
        "coalesce / HASH",
        dialect.suggest_partition_coalesce(
            PartitionCoalesceRequest(PartitionStrategy.HASH, table=events, count=2)
        ),
    )

    # add: ALTER TABLE ... ADD PARTITION with a new definition.
    new_def = (
        PartitionDefinitionExpression(
            dialect, "p3", less_than=(MariaDBPartitionValue(dialect, 40),)
        ),
    )
    render(
        "add / RANGE",
        dialect.suggest_partition_add(
            PartitionAddRequest(range_strategy, table=events, definitions=new_def)
        ),
    )

    # drop: names are read from the request's own field.
    render(
        "drop / explicit names",
        dialect.suggest_partition_drop(
            PartitionDropRequest(range_strategy, table=events, names=["p0"])
        ),
    )

    # split: ALTER TABLE ... REORGANIZE PARTITION ... INTO.
    split_into = (
        PartitionDefinitionExpression(
            dialect, "p1a", less_than=(MariaDBPartitionValue(dialect, 15),)
        ),
        PartitionDefinitionExpression(
            dialect, "p1b", less_than=(MariaDBPartitionValue(dialect, 20),)
        ),
    )
    render(
        "split / RANGE",
        dialect.suggest_partition_split(
            PartitionSplitRequest(
                range_strategy, table=events, source="p1", target=split_into
            )
        ),
    )

    # merge: MariaDB does not implement the protocol -> a structural skip, not a value.
    resolve(
        "merge / RANGE (structurally absent)",
        dialect,
        PartitionMergeRequest(range_strategy, table=events, source="p1", target=split_into),
    )

    # retention: one DROP PARTITION per RANGE definition older than the cutoff.
    render(
        "retention / RANGE",
        dialect.suggest_partition_retention(
            PartitionRetentionRequest(
                range_strategy, table=events, definitions=defs, cutoff=20
            )
        ),
    )
    list_defs = (
        PartitionDefinitionExpression(
            dialect, "p_east", in_values=(MariaDBPartitionValue(dialect, "east"),)
        ),
    )
    render(
        "retention / LIST (unsupported)",
        dialect.suggest_partition_retention(
            PartitionRetentionRequest(
                PartitionStrategy.LIST, table=events, definitions=list_defs, cutoff=20
            )
        ),
    )

    # Unknown strategy on a lifecycle point -> an explicit refusal with the
    # operation's own alternatives. "WRONG" is a word the strategy vocabulary
    # does not name, which is the case the dialect answers rather than renders.
    render(
        "add / unknown strategy",
        dialect.suggest_partition_add(
            PartitionAddRequest("WRONG", table=events, definitions=new_def)
        ),
    )
    render(
        "drop / unknown strategy",
        dialect.suggest_partition_drop(
            PartitionDropRequest("WRONG", table=events, names=["p0"])
        ),
    )
    render(
        "split / unknown strategy",
        dialect.suggest_partition_split(
            PartitionSplitRequest("WRONG", table=events, source="p1", target=split_into)
        ),
    )


if __name__ == "__main__":
    main()
