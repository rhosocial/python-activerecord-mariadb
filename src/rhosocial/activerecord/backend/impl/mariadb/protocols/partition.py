# src/rhosocial/activerecord/backend/impl/mariadb/protocols/partition.py
"""MariaDB table partitioning protocol."""

from typing import Any, Protocol, Sequence, Tuple, runtime_checkable

from rhosocial.activerecord.backend.dialect.protocols import PartitionSupport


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






    def render_partition_definition(self, expr: Any) -> Tuple[str, tuple]:
        """Format a MariaDB PARTITION definition."""
        ...

    def format_subpartition_clause(self, expr: Any) -> Tuple[str, tuple]:
        """Format a ``SUBPARTITION BY HASH|KEY`` clause.

        MariaDB accepts only HASH and KEY subpartitioning; a RANGE or LIST
        strategy is refused at construction with ``UnsupportedFeatureError``.
        """
        ...

    def format_partition_max_value(self, expr: Any) -> Tuple[str, tuple]:
        """Format the ``MAXVALUE`` partition boundary token."""
        ...

    def format_partition_value(self, expr: Any) -> Tuple[str, tuple]:
        """Format a MariaDB partition boundary value."""
        ...








    def render_partition_name_list(self, expr: Sequence[str]) -> Tuple[str, tuple]:
        """Format a non-empty list of partition names."""
        ...

    def format_get_partitions_expression(self, expr: Any) -> Tuple[str, tuple]:
        """Format the ``information_schema.PARTITIONS`` lookup query."""
        ...
