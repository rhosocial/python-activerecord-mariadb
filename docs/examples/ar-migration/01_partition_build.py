# docs/examples/ar-migration/01_partition_build.py
"""MariaDB AR migration example: offline dry-run of the partition BUILD suggestion.

No database and no ``ctx.apply()`` are involved.  We construct a ``MariaDBDialect``
with no connection, build an explicit ``PartitionBuildRequest``, ask the dialect
for its build suggestion, and print the SQL rendered by each expression's
``to_sql()``.

MariaDB is one of the few backends with eight distinct ``PARTITION BY`` spellings;
this script walks all eight, one subpartitioned build, and the explicit
"unsupported strategy" path.  The request contract is intentionally small:
``keys`` is a sequence of column names, ``definitions`` is a sequence of
``PartitionDefinitionExpression`` nodes, ``count`` drives the HASH/KEY variants,
and ``subpartition`` carries the ``SUBPARTITION BY`` declaration. The strategy
argument is a ``PartitionStrategy`` member.
"""

from rhosocial.activerecord.backend.expression.statements import (
    PartitionDefinitionExpression,
)
from rhosocial.activerecord.backend.suggestion import (
    PartitionBuildRequest,
    PartitionStrategy,
    PartitionSubpartition,
    SuggestionValueState,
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


def main():
    dialect = MariaDBDialect()

    # RANGE / RANGE COLUMNS: less_than boundaries on one (or more) keys.
    range_defs = (
        PartitionDefinitionExpression(
            dialect, "p0", less_than=(MariaDBPartitionValue(dialect, 10),)
        ),
        PartitionDefinitionExpression(
            dialect, "p1", less_than=(MariaDBPartitionValue(dialect, 20),)
        ),
    )
    render(
        "build / RANGE",
        dialect.suggest_partition_build(
            PartitionBuildRequest(
                PartitionStrategy.RANGE, keys=["created_at"], definitions=range_defs
            )
        ),
    )
    render(
        "build / RANGE COLUMNS",
        dialect.suggest_partition_build(
            PartitionBuildRequest(
                PartitionStrategy.RANGE_COLUMNS, keys=["created_at"], definitions=range_defs
            )
        ),
    )

    # LIST / LIST COLUMNS: in_values boundaries instead of less_than.
    list_defs = (
        PartitionDefinitionExpression(
            dialect, "p_east", in_values=(MariaDBPartitionValue(dialect, "east"),)
        ),
        PartitionDefinitionExpression(
            dialect, "p_west", in_values=(MariaDBPartitionValue(dialect, "west"),)
        ),
    )
    render(
        "build / LIST",
        dialect.suggest_partition_build(
            PartitionBuildRequest(
                PartitionStrategy.LIST, keys=["region"], definitions=list_defs
            )
        ),
    )
    render(
        "build / LIST COLUMNS",
        dialect.suggest_partition_build(
            PartitionBuildRequest(
                PartitionStrategy.LIST_COLUMNS, keys=["region"], definitions=list_defs
            )
        ),
    )

    # HASH / LINEAR HASH / KEY / LINEAR KEY: a key plus a partition count.
    for strategy in (
        PartitionStrategy.HASH,
        PartitionStrategy.LINEAR_HASH,
        PartitionStrategy.KEY,
        PartitionStrategy.LINEAR_KEY,
    ):
        render(
            f"build / {strategy}",
            dialect.suggest_partition_build(
                PartitionBuildRequest(strategy, keys=["id"], count=4)
            ),
        )

    # A subpartition declaration appends SUBPARTITION BY to a RANGE/LIST parent.
    subpartition = PartitionSubpartition(
        strategy=PartitionStrategy.HASH, keys=["tenant_id"], count=2
    )
    render(
        "build / RANGE subpartitioned",
        dialect.suggest_partition_build(
            PartitionBuildRequest(
                PartitionStrategy.RANGE,
                keys=["created_at"],
                definitions=range_defs,
                subpartition=subpartition,
            )
        ),
    )

    # A HASH parent has no SUBPARTITION BY slot: the answer is a refusal.
    render(
        "build / HASH subpartitioned (unsupported)",
        dialect.suggest_partition_build(
            PartitionBuildRequest(
                PartitionStrategy.HASH,
                keys=["id"],
                count=4,
                subpartition=subpartition,
            )
        ),
    )

    # Unknown strategy: a refusal, no expression and no SQL. The word is
    # deliberately one the strategy vocabulary does not name.
    render(
        "build / unknown strategy",
        dialect.suggest_partition_build(PartitionBuildRequest("NOT A STRATEGY")),
    )


if __name__ == "__main__":
    main()
