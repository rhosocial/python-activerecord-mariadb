# src/rhosocial/activerecord/backend/impl/mariadb/protocols/partition.py
"""MariaDB table partitioning protocol."""

from typing import Protocol, Tuple, runtime_checkable, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.protocols import PartitionSupport

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.impl.mariadb.expression.operators.partition import (
        MariaDBGetPartitionsExpression,
    )
    from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
        MariaDBPartitionMaxValue,
        MariaDBPartitionValue,
        MariaDBSubpartitionClause,
    )
    from rhosocial.activerecord.backend.expression.statements import (
        PartitionDefinitionExpression,
        PartitionOptionsExpression,
    )


@runtime_checkable
class MariaDBPartitionSupport(PartitionSupport, Protocol):
    """MariaDB table partitioning protocol.

    MariaDB supports partitioning via the storage engine interface.
    This protocol extends the generic PartitionSupport contract with
    MariaDB-specific strategies.

    Version Requirements:
    - MariaDB 10.0+ (partitioning via InnoDB)
    """

    def supports_range_columns_partitioning(self) -> bool:
        """Whether RANGE COLUMNS partitioning is supported."""
        ...

    def supports_list_columns_partitioning(self) -> bool:
        """Whether LIST COLUMNS partitioning is supported."""
        ...

    def supports_key_table_partitioning(self) -> bool:
        """Whether KEY partitioning is supported."""
        ...

    def supports_partition_value_maxvalue(self) -> bool:
        """Whether MAXVALUE partition boundary token is supported."""
        ...

    def supports_system_time_partitioning(self) -> bool:
        """Whether SYSTEM_TIME partitioning is supported."""
        ...






    def format_partition_definition_expression(
        self, expr: "PartitionDefinitionExpression"
    ) -> Tuple[str, tuple]:
        """Format a MariaDB PARTITION definition."""
        ...

    def format_subpartition_clause(self, expr: "MariaDBSubpartitionClause") -> Tuple[str, tuple]:
        """Format a ``SUBPARTITION BY HASH|KEY`` clause.

        MariaDB accepts only HASH and KEY subpartitioning; a RANGE or LIST
        strategy is refused at construction with ``UnsupportedFeatureError``.
        """
        ...

    def format_partition_max_value(self, expr: "MariaDBPartitionMaxValue") -> Tuple[str, tuple]:
        """Format the ``MAXVALUE`` partition boundary token."""
        ...

    def format_partition_value(self, expr: "MariaDBPartitionValue") -> Tuple[str, tuple]:
        """Format a MariaDB partition boundary value."""
        ...

    def format_partition_options_expression(
        self, expr: "PartitionOptionsExpression"
    ) -> Tuple[str, tuple]:
        """Format MariaDB partition definition options."""
        ...








    def format_get_partitions_expression(self, expr: "MariaDBGetPartitionsExpression") -> Tuple[str, tuple]:
        """Format the ``information_schema.PARTITIONS`` lookup query."""
        ...
