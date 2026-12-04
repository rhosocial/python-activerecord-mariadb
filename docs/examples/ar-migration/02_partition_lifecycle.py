# docs/examples/ar-migration/02_partition_lifecycle.py
"""MariaDB AR migration example: offline dry-run of the partition LIFECYCLE suggestions.

Everything here is offline: a connection-less ``MariaDBDialect`` answers the
lifecycle protocols with MariaDB-owned expression nodes, and the only SQL shown
is what ``expr.to_sql()`` renders.  No hand-built SQL text and no ``ctx.apply()``.

Covered: table_drop, table_alter, add, drop, split, merge, retention, and the
explicit unsupported (``operations is False``) paths.  Every call takes one
``PartitionRequest``: ``table``, ``definitions``, ``names``, ``source``, ``target``,
``cutoff``, ``count`` and ``mode`` are named fields, built by the matching
``PartitionRequest.for_*`` intent constructor.  ``table_drop`` still needs a table.
"""

from rhosocial.activerecord.backend.expression import Column
from rhosocial.activerecord.backend.expression.statements import (
    PartitionByHashClause,
    PartitionByListClause,
    PartitionByRangeClause,
    PartitionDefinitionExpression,
)
from rhosocial.activerecord.backend.suggestion import PartitionRequest

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
    MariaDBPartitionValue,
)


def _strategy(dialect, word):
    """Build the strategy clause node for a partition-by word."""
    keys = (Column(dialect, "id"),)
    if word == "RANGE":
        return PartitionByRangeClause(dialect, keys)
    if word == "LIST":
        return PartitionByListClause(dialect, keys)
    if word == "HASH":
        return PartitionByHashClause(dialect, keys)
    return word


def render(label, suggestion):
    """Render a suggestion's expression tuple using only expr.to_sql()."""
    print(f"\n=== {label} ===")
    operations = suggestion.operations
    if operations is False:
        print("unsupported: operations is False (no SQL rendered)")
        return
    if operations is None:
        print("nothing to do: operations is None")
        return
    for index, expr in enumerate(operations, 1):
        sql, params = expr.to_sql()
        print(f"[{index}] {type(expr).__name__}")
        print(sql)
        if params:
            print(f"    params: {params}")


def main():
    dialect = MariaDBDialect()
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
    range_strategy = _strategy(dialect, "RANGE")

    # table_drop: a target table is required; without one the answer is False.
    render(
        "table_drop / no table",
        dialect.suggest_partition_table_drop(PartitionRequest.for_table_drop(range_strategy)),
    )
    render(
        "table_drop / with table",
        dialect.suggest_partition_table_drop(
            PartitionRequest.for_table_drop(range_strategy, table="events")
        ),
    )

    # table_alter: HASH/KEY -> COALESCE PARTITION; RANGE/LIST -> REMOVE PARTITIONING.
    render(
        "table_alter / HASH -> COALESCE",
        dialect.suggest_partition_table_alter(
            PartitionRequest.for_table_alter(_strategy(dialect, "HASH"), table="events", count=2)
        ),
    )
    render(
        "table_alter / RANGE -> REMOVE",
        dialect.suggest_partition_table_alter(
            PartitionRequest.for_table_alter(range_strategy, table="events")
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
            PartitionRequest.for_add(range_strategy, table="events", definitions=new_def)
        ),
    )

    # drop: names can be given explicitly or read back from the definitions.
    render(
        "drop / explicit names",
        dialect.suggest_partition_drop(
            PartitionRequest.for_drop(range_strategy, table="events", names=["p0"])
        ),
    )
    render(
        "drop / names from definitions",
        dialect.suggest_partition_drop(
            PartitionRequest.for_drop(
                range_strategy, table="events", names=[definition.name for definition in defs]
            )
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
            PartitionRequest.for_split(
                range_strategy, table="events", source="p1", target=split_into
            )
        ),
    )

    # merge: MariaDB has no MERGE PARTITION DDL -> always unsupported.
    render(
        "merge / RANGE (always False)",
        dialect.suggest_partition_merge(
            PartitionRequest.for_merge(
                range_strategy, table="events", source="p1", target=split_into
            )
        ),
    )

    # retention: one DROP PARTITION per RANGE definition older than the cutoff.
    render(
        "retention / RANGE",
        dialect.suggest_partition_retention(
            PartitionRequest.for_retention(
                range_strategy, table="events", definitions=defs, cutoff=20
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
            PartitionRequest.for_retention(
                _strategy(dialect, "LIST"), table="events", definitions=list_defs, cutoff=20
            )
        ),
    )

    # Unsupported strategy on the lifecycle points -> explicit False tri-state.
    wrong_requests = {
        "add": PartitionRequest.for_add("WRONG", table="events", definitions=new_def),
        "drop": PartitionRequest.for_drop("WRONG", table="events", names=["p0"]),
        "split": PartitionRequest.for_split(
            "WRONG", table="events", source="p1", target=split_into
        ),
        "table_alter": PartitionRequest.for_table_alter("WRONG", table="events"),
    }
    for name, request in wrong_requests.items():
        render(
            f"{name} / unknown strategy",
            getattr(dialect, f"suggest_partition_{name}")(request),
        )


if __name__ == "__main__":
    main()
