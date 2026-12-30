# src/rhosocial/activerecord/backend/impl/mariadb/mixins/partition_maintenance.py
"""MariaDB's parent-partition maintenance capabilities and formatters."""

from typing import Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.dialect.mixins import PartitionMaintenanceMixin
from rhosocial.activerecord.backend.expression.objects import Table

from .backend import MARIADB_VERSION_BOUNDARIES

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.impl.mariadb.expression.operators.partition import (
        MariaDBAddPartitionExpression,
        MariaDBAnalyzePartitionExpression,
        MariaDBCheckPartitionExpression,
        MariaDBCoalescePartitionExpression,
        MariaDBDropPartitionExpression,
        MariaDBExchangePartitionStatement,
        MariaDBOptimizePartitionExpression,
        MariaDBRebuildPartitionExpression,
        MariaDBRemovePartitioningExpression,
        MariaDBRepairPartitionExpression,
        MariaDBReorganizePartitionExpression,
        MariaDBTruncatePartitionExpression,
    )


class MariaDBPartitionMaintenanceMixin(PartitionMaintenanceMixin):
    """MariaDB's specific maintenance subset."""

    __capability_gate__ = False

    def supports_add_partition(self) -> bool:
        return True

    def supports_drop_partition(self) -> bool:
        return True

    def supports_truncate_partition(self) -> bool:
        return True

    def supports_reorganize_partition(self) -> bool:
        return True

    def supports_attach_partition(self) -> bool:
        return False

    def supports_detach_partition(self) -> bool:
        return False

    def supports_remove_partitioning(self) -> bool:
        return True

    def supports_coalesce_partition(self) -> bool:
        return True

    def supports_exchange_partition(self) -> bool:
        """Whether ALTER TABLE ... EXCHANGE PARTITION is supported.

        The bare statement is accepted from 10.2 (the oldest measured
        version); this probe answers for the statement itself, not for the
        validation options, which have their own probes below.
        """
        return True

    def supports_exchange_partition_with_validation(self) -> bool:
        """Whether ``EXCHANGE PARTITION ... WITH VALIDATION`` parses.

        Measured live (direct connections, TLSv1.2, fresh tables per case,
        a sentinel on every connection): ``WITH VALIDATION`` is a syntax
        error (errno 1064) on 10.2.44 / 10.3.39 / 10.4.34 / 10.5.29 / 10.6.28
        / 10.11.19 / 11.0.6 / 11.1.6 / 11.2.6 / 11.3.2, and parses from
        11.4.13 (empty exchange accepted; a mismatching row fails at runtime
        with errno 1737, which proves the statement parsed). 11.3.2 is the
        last measured rejection and 11.4.13 the first acceptance, so the
        boundary is 11.4.0.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES["EXCHANGE_PARTITION_VALIDATION"])

    def supports_exchange_partition_without_validation(self) -> bool:
        """Whether ``EXCHANGE PARTITION ... WITHOUT VALIDATION`` parses.

        Same measured boundary as :meth:`supports_exchange_partition_with_validation`
        (syntax error through 11.3.2, parsed from 11.4.13). The option is
        honored rather than parsed-and-ignored: on 11.4+ a mismatching row is
        exchanged successfully under ``WITHOUT VALIDATION``, while the bare
        form and ``WITH VALIDATION`` fail with errno 1737.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES["EXCHANGE_PARTITION_VALIDATION"])

    def supports_analyze_partition(self) -> bool:
        return True

    def supports_check_partition(self) -> bool:
        return True

    def supports_optimize_partition(self) -> bool:
        return True

    def supports_rebuild_partition(self) -> bool:
        return True

    def supports_repair_partition(self) -> bool:
        return True

    def format_add_partition_statement(self, expr: "MariaDBAddPartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... ADD PARTITION``."""

        if not self.supports_add_partition():
            raise UnsupportedFeatureError(self.name, "ADD PARTITION")
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        table_sql, table_params = expr.table.to_sql()
        params: list = list(table_params)
        definition_sql_parts = []
        for partition in expr.partitions:
            definition_sql, definition_params = self.format_partition_definition_expression(partition)
            definition_sql_parts.append(definition_sql)
            params.extend(definition_params)
        sql = f"ALTER TABLE {table_sql} ADD PARTITION " f"({', '.join(definition_sql_parts)})"
        return sql, tuple(params)

    def format_drop_partition_statement(self, expr: "MariaDBDropPartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... DROP PARTITION``."""

        if not self.supports_drop_partition():
            raise UnsupportedFeatureError(self.name, "DROP PARTITION")
        table_sql, table_params = expr.table.to_sql()
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        partitions = ", ".join(
            self.format_identifier(partition) for partition in expr.partitions
        )
        return f"ALTER TABLE {table_sql} DROP PARTITION {partitions}", tuple(table_params)

    def format_truncate_partition_statement(self, expr: "MariaDBTruncatePartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... TRUNCATE PARTITION``."""

        if not self.supports_truncate_partition():
            raise UnsupportedFeatureError(self.name, "TRUNCATE PARTITION")
        table_sql, table_params = expr.table.to_sql()
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        partitions = ", ".join(
            self.format_identifier(partition) for partition in expr.partitions
        )
        return (
            f"ALTER TABLE {table_sql} TRUNCATE PARTITION {partitions}",
            tuple(table_params),
        )

    def format_reorganize_partition_statement(self, expr: "MariaDBReorganizePartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... REORGANIZE PARTITION``."""

        if not self.supports_reorganize_partition():
            raise UnsupportedFeatureError(self.name, "REORGANIZE PARTITION")
        if not expr.into:
            raise ValueError("into must not be empty")
        table_sql, table_params = expr.table.to_sql()
        params: list = list(table_params)
        into_sql_parts = []
        for partition in expr.into:
            definition_sql, definition_params = self.format_partition_definition_expression(partition)
            into_sql_parts.append(definition_sql)
            params.extend(definition_params)
        if isinstance(expr.partition, str):
            partition_sql = self.format_identifier(expr.partition)
        else:
            if not expr.partition:
                raise ValueError("partitions must not be empty")
            partition_sql = ", ".join(
                self.format_identifier(partition) for partition in expr.partition
            )
        sql = (
            f"ALTER TABLE {table_sql} REORGANIZE PARTITION "
            f"{partition_sql} INTO "
            f"({', '.join(into_sql_parts)})"
        )
        return sql, tuple(params)

    def format_exchange_partition_statement(self, expr: "MariaDBExchangePartitionStatement") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... EXCHANGE PARTITION ... WITH TABLE ...``.

        The validation clause is a two-spelling alternative; each requested
        spelling is consumed through its own probe: refused by name when the
        configured version's grammar does not accept it (measured boundary:
        11.4), formatted when it does. Neither parameter set formats no clause.

        The objects are checked before they are formatted because a partition
        statement names tables and only tables: a View or a Sequence in either
        slot would be formatted through its own formatter and produce a well-formed
        ALTER TABLE against the wrong kind of object.
        """

        if not self.supports_exchange_partition():
            raise UnsupportedFeatureError(self.name, "EXCHANGE PARTITION")
        if not isinstance(expr.table, Table):
            raise TypeError(
                "MariaDBExchangePartitionStatement.table must be a Table, "
                f"got {type(expr.table).__name__}"
            )
        if not isinstance(expr.exchange_table, Table):
            raise TypeError(
                "MariaDBExchangePartitionStatement.exchange_table must be a Table, "
                f"got {type(expr.exchange_table).__name__}"
            )
        if expr.with_validation:
            if not self.supports_exchange_partition_with_validation():
                raise UnsupportedFeatureError(
                    self.name,
                    "EXCHANGE PARTITION WITH VALIDATION",
                    f"{self.name} does not support EXCHANGE PARTITION WITH VALIDATION.",
                )
            validation = " WITH VALIDATION"
        elif expr.without_validation:
            if not self.supports_exchange_partition_without_validation():
                raise UnsupportedFeatureError(
                    self.name,
                    "EXCHANGE PARTITION WITHOUT VALIDATION",
                    f"{self.name} does not support EXCHANGE PARTITION WITHOUT VALIDATION.",
                )
            validation = " WITHOUT VALIDATION"
        else:
            # The pair is unspecified; the caller did not ask for either
            # spelling, so no clause is picked on their behalf.
            validation = ""
        table_sql, table_params = expr.table.to_sql()
        exchange_table_sql, exchange_table_params = expr.exchange_table.to_sql()
        sql = (
            f"ALTER TABLE {table_sql} EXCHANGE PARTITION "
            f"{self.format_identifier(expr.partition)} WITH TABLE {exchange_table_sql}{validation}"
        )
        return sql, tuple(table_params) + tuple(exchange_table_params)

    def format_remove_partitioning_statement(self, expr: "MariaDBRemovePartitioningExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... REMOVE PARTITIONING``."""

        if not self.supports_remove_partitioning():
            raise UnsupportedFeatureError(self.name, "REMOVE PARTITIONING")
        table_sql, table_params = expr.table.to_sql()
        return f"ALTER TABLE {table_sql} REMOVE PARTITIONING", tuple(table_params)

    def format_coalesce_partition_statement(self, expr: "MariaDBCoalescePartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... COALESCE PARTITION``."""

        if not self.supports_coalesce_partition():
            raise UnsupportedFeatureError(self.name, "COALESCE PARTITION")
        table_sql, table_params = expr.table.to_sql()
        return (
            f"ALTER TABLE {table_sql} COALESCE PARTITION {expr.count}",
            tuple(table_params),
        )

    def format_analyze_partition_statement(self, expr: "MariaDBAnalyzePartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... ANALYZE PARTITION``.

        Raises:
            UnsupportedFeatureError: If the server does not support
                ANALYZE PARTITION.
        """
        if not self.supports_analyze_partition():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "ANALYZE PARTITION")
        table_sql, table_params = expr.table.to_sql()
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        partitions = ", ".join(
            self.format_identifier(partition) for partition in expr.partitions
        )
        return (
            f"ALTER TABLE {table_sql} ANALYZE PARTITION {partitions}",
            tuple(table_params),
        )

    def format_check_partition_statement(self, expr: "MariaDBCheckPartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... CHECK PARTITION``.

        Raises:
            UnsupportedFeatureError: If the server does not support
                CHECK PARTITION.
        """
        if not self.supports_check_partition():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "CHECK PARTITION")
        table_sql, table_params = expr.table.to_sql()
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        partitions = ", ".join(
            self.format_identifier(partition) for partition in expr.partitions
        )
        return (
            f"ALTER TABLE {table_sql} CHECK PARTITION {partitions}",
            tuple(table_params),
        )

    def format_optimize_partition_statement(self, expr: "MariaDBOptimizePartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... OPTIMIZE PARTITION``.

        Raises:
            UnsupportedFeatureError: If the server does not support
                OPTIMIZE PARTITION.
        """
        if not self.supports_optimize_partition():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "OPTIMIZE PARTITION")
        table_sql, table_params = expr.table.to_sql()
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        partitions = ", ".join(
            self.format_identifier(partition) for partition in expr.partitions
        )
        return (
            f"ALTER TABLE {table_sql} OPTIMIZE PARTITION {partitions}",
            tuple(table_params),
        )

    def format_rebuild_partition_statement(self, expr: "MariaDBRebuildPartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... REBUILD PARTITION``.

        Raises:
            UnsupportedFeatureError: If the server does not support
                REBUILD PARTITION.
        """
        if not self.supports_rebuild_partition():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "REBUILD PARTITION")
        table_sql, table_params = expr.table.to_sql()
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        partitions = ", ".join(
            self.format_identifier(partition) for partition in expr.partitions
        )
        return (
            f"ALTER TABLE {table_sql} REBUILD PARTITION {partitions}",
            tuple(table_params),
        )

    def format_repair_partition_statement(self, expr: "MariaDBRepairPartitionExpression") -> Tuple[str, tuple]:
        """Format ``ALTER TABLE ... REPAIR PARTITION``.

        Raises:
            UnsupportedFeatureError: If the server does not support
                REPAIR PARTITION.
        """
        if not self.supports_repair_partition():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "REPAIR PARTITION")
        table_sql, table_params = expr.table.to_sql()
        if not expr.partitions:
            raise ValueError("partitions must not be empty")
        partitions = ", ".join(
            self.format_identifier(partition) for partition in expr.partitions
        )
        return (
            f"ALTER TABLE {table_sql} REPAIR PARTITION {partitions}",
            tuple(table_params),
        )

__all__ = ["MariaDBPartitionMaintenanceMixin"]
