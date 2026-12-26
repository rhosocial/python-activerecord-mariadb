# src/rhosocial/activerecord/backend/impl/mariadb/mixins/partition.py
"""MariaDB table partitioning mixin.

MariaDB supports the same partitioning strategies as MySQL (RANGE, LIST,
HASH, KEY, RANGE COLUMNS, LIST COLUMNS, LINEAR variants, and subpartitioning).
"""

from typing import Any, Optional, Sequence, Tuple, TYPE_CHECKING


if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.statements import (
        PartitionClause,
        PartitionOptionsExpression,
    )
    from ..expression.operators.partition import (
        MariaDBGetPartitionsExpression,
    )
    from ..expression.query_parts.partition import (
        MariaDBPartitionMaxValue,
        MariaDBPartitionValue,
        MariaDBSubpartitionClause,
    )


def _normalise_strategy_words(value: object) -> str:
    """A declared strategy name upper-cased with its whitespace collapsed."""
    return " ".join(str(value).strip().upper().split())


class MariaDBPartitionMixin:
    """MariaDB table partitioning implementation."""
    # Each member answers its own question; there is no group-level gate.
    __capability_gate__ = False

    def supports_table_partitioning(self) -> bool:
        return True

    def supports_partitioned_table_creation(self) -> bool:
        return True

    def supports_range_table_partitioning(self) -> bool:
        return True

    def supports_list_table_partitioning(self) -> bool:
        return True

    def supports_hash_table_partitioning(self) -> bool:
        return True

    def supports_key_table_partitioning(self) -> bool:
        return True

    def supports_subpartitioning(self) -> bool:
        return True

    def supports_range_columns_partitioning(self) -> bool:
        return True

    def supports_list_columns_partitioning(self) -> bool:
        return True

    def supports_linear_hash_partitioning(self) -> bool:
        return True

    def supports_linear_key_partitioning(self) -> bool:
        return True







    def supports_partition_metadata_introspection(self) -> bool:
        return True

    def supports_partition_definition_options(self) -> bool:
        return True

    def supports_partition_value_maxvalue(self) -> bool:
        return True

    def supports_system_time_partitioning(self) -> bool:
        return True











    def format_partition_clause(self, expr: "PartitionClause") -> Tuple[str, tuple]:
        """Format a MariaDB ``PARTITION BY`` clause.

        Dispatches on the normalized strategy name; the key list and optional
        partition definitions are rendered inline.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

        if not self.supports_table_partitioning():
            raise UnsupportedFeatureError(self.name, "table partitioning")
        if not self.supports_partitioned_table_creation():
            raise UnsupportedFeatureError(self.name, "partitioned table creation")

        method = expr.method.upper()
        if method == "RANGE":
            return self.render_partition_by_range(expr)
        if method == "RANGE COLUMNS":
            return self.render_partition_by_range_columns(expr)
        if method == "LIST":
            return self.render_partition_by_list(expr)
        if method == "LIST COLUMNS":
            return self.render_partition_by_list_columns(expr)
        if method in {"HASH", "LINEAR HASH"}:
            return self.render_partition_by_hash(expr)
        if method in {"KEY", "LINEAR KEY"}:
            return self.render_partition_by_key(expr)
        if method == "SYSTEM_TIME":
            return self.render_partition_by_system_time(expr)
        raise ValueError(f"Invalid MariaDB partition method: {expr.method}")

    def _format_partition_key_list(self, keys: Sequence[Any]) -> Tuple[str, tuple]:
        key_sql_parts = []
        params: list = []
        for key in keys:
            key_sql, key_params = key.to_sql()
            key_sql_parts.append(key_sql)
            params.extend(key_params)
        return ", ".join(key_sql_parts), tuple(params)

    def _append_partition_definitions(
        self, sql: str, params: list, partitions: Sequence[Any]
    ) -> Tuple[str, tuple]:
        if not partitions:
            return sql, tuple(params)
        definition_sql_parts = []
        for partition in partitions:
            definition_sql, definition_params = self.render_partition_definition(partition)
            definition_sql_parts.append(definition_sql)
            params.extend(definition_params)
        return f"{sql} ({', '.join(definition_sql_parts)})", tuple(params)

    def render_partition_by_range(self, expr: Any) -> Tuple[str, tuple]:
        """Format ``PARTITION BY RANGE (...)`` with optional definitions."""
        if not self.supports_range_table_partitioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "RANGE partitioning")
        keys_sql, params = self._format_partition_key_list(expr.keys)
        params = list(params)
        sql = f" PARTITION BY RANGE ({keys_sql})"
        # Named definitions belong to the MariaDB clause node; the core
        # clause carries none, so their presence is a class question.
        from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts import (
            MariaDBPartitionByRange,
        )

        subpartition_by = (
            expr.subpartition_by if isinstance(expr, MariaDBPartitionByRange) else None
        )
        if subpartition_by is not None:
            sub_sql, sub_params = self.format_subpartition_clause(subpartition_by)
            sql = f"{sql}{sub_sql}"
            params.extend(sub_params)
        partitions = expr.partitions if isinstance(expr, MariaDBPartitionByRange) else ()
        return self._append_partition_definitions(sql, list(params), partitions)

    def render_partition_by_range_columns(self, expr: Any) -> Tuple[str, tuple]:
        """Format ``PARTITION BY RANGE COLUMNS (...)`` with optional definitions."""
        if not self.supports_range_columns_partitioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "RANGE COLUMNS partitioning")
        keys_sql, params = self._format_partition_key_list(expr.keys)
        params = list(params)
        sql = f" PARTITION BY RANGE COLUMNS ({keys_sql})"
        # Named definitions belong to the MariaDB clause node; the core
        # clause carries none, so their presence is a class question.
        from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts import (
            MariaDBPartitionByRangeColumns,
        )

        subpartition_by = (
            expr.subpartition_by if isinstance(expr, MariaDBPartitionByRangeColumns) else None
        )
        if subpartition_by is not None:
            sub_sql, sub_params = self.format_subpartition_clause(subpartition_by)
            sql = f"{sql}{sub_sql}"
            params.extend(sub_params)
        partitions = expr.partitions if isinstance(expr, MariaDBPartitionByRangeColumns) else ()
        return self._append_partition_definitions(sql, list(params), partitions)

    def render_partition_by_list(self, expr: Any) -> Tuple[str, tuple]:
        """Format ``PARTITION BY LIST (...)`` with optional definitions."""
        if not self.supports_list_table_partitioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "LIST partitioning")
        keys_sql, params = self._format_partition_key_list(expr.keys)
        params = list(params)
        sql = f" PARTITION BY LIST ({keys_sql})"
        # Named definitions belong to the MariaDB clause node; the core
        # clause carries none, so their presence is a class question.
        from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts import (
            MariaDBPartitionByList,
        )

        subpartition_by = expr.subpartition_by if isinstance(expr, MariaDBPartitionByList) else None
        if subpartition_by is not None:
            sub_sql, sub_params = self.format_subpartition_clause(subpartition_by)
            sql = f"{sql}{sub_sql}"
            params.extend(sub_params)
        partitions = expr.partitions if isinstance(expr, MariaDBPartitionByList) else ()
        return self._append_partition_definitions(sql, list(params), partitions)

    def render_partition_by_list_columns(self, expr: Any) -> Tuple[str, tuple]:
        """Format ``PARTITION BY LIST COLUMNS (...)`` with optional definitions."""
        if not self.supports_list_columns_partitioning():
            from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

            raise UnsupportedFeatureError(self.name, "LIST COLUMNS partitioning")
        keys_sql, params = self._format_partition_key_list(expr.keys)
        params = list(params)
        sql = f" PARTITION BY LIST COLUMNS ({keys_sql})"
        # Named definitions belong to the MariaDB clause node; the core
        # clause carries none, so their presence is a class question.
        from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts import (
            MariaDBPartitionByListColumns,
        )

        subpartition_by = (
            expr.subpartition_by if isinstance(expr, MariaDBPartitionByListColumns) else None
        )
        if subpartition_by is not None:
            sub_sql, sub_params = self.format_subpartition_clause(subpartition_by)
            sql = f"{sql}{sub_sql}"
            params.extend(sub_params)
        partitions = expr.partitions if isinstance(expr, MariaDBPartitionByListColumns) else ()
        return self._append_partition_definitions(sql, list(params), partitions)

    def render_partition_by_hash(self, expr: Any) -> Tuple[str, tuple]:
        """Format ``PARTITION BY [LINEAR] HASH (...) [PARTITIONS n]``."""
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

        if not self.supports_hash_table_partitioning():
            raise UnsupportedFeatureError(self.name, "HASH partitioning")
        linear = expr.method.upper() == "LINEAR HASH"
        if linear and not self.supports_linear_hash_partitioning():
            raise UnsupportedFeatureError(self.name, "LINEAR HASH partitioning")
        keyword = "LINEAR HASH" if linear else "HASH"
        keys_sql, params = self._format_partition_key_list(expr.keys)
        params = list(params)
        sql = f" PARTITION BY {keyword} ({keys_sql})"
        # ``partitions_count`` belongs to the MariaDB clause node; the core
        # clause has no count, so its presence is a class question.
        from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts import (
            MariaDBPartitionByHash,
        )

        partitions_count = (
            expr.partitions_count if isinstance(expr, MariaDBPartitionByHash) else None
        )
        if partitions_count is not None:
            if not isinstance(partitions_count, int) or partitions_count <= 0:
                raise ValueError("partitions_count must be a positive integer")
            sql = f"{sql} PARTITIONS {partitions_count}"
        return sql, tuple(params)

    def render_partition_by_key(self, expr: Any) -> Tuple[str, tuple]:
        """Format ``PARTITION BY [LINEAR] KEY (...) [PARTITIONS n]``."""
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

        if not self.supports_key_table_partitioning():
            raise UnsupportedFeatureError(self.name, "KEY partitioning")
        linear = expr.method.upper() == "LINEAR KEY"
        if linear and not self.supports_linear_key_partitioning():
            raise UnsupportedFeatureError(self.name, "LINEAR KEY partitioning")
        keyword = "LINEAR KEY" if linear else "KEY"
        keys_sql, params = self._format_partition_key_list(expr.keys)
        params = list(params)
        sql = f" PARTITION BY {keyword} ({keys_sql})"
        # ``partitions_count`` belongs to the MariaDB clause node; the core
        # clause has no count, so its presence is a class question.
        from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts import (
            MariaDBPartitionByKey,
        )

        partitions_count = (
            expr.partitions_count if isinstance(expr, MariaDBPartitionByKey) else None
        )
        if partitions_count is not None:
            if not isinstance(partitions_count, int) or partitions_count <= 0:
                raise ValueError("partitions_count must be a positive integer")
            sql = f"{sql} PARTITIONS {partitions_count}"
        return sql, tuple(params)

    def render_partition_by_system_time(self, expr: Any) -> Tuple[str, tuple]:
        """Format ``PARTITION BY SYSTEM_TIME`` with optional controls."""
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
        from rhosocial.activerecord.backend.expression.bases import BaseExpression
        from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts import (
            MariaDBPartitionBySystemTime,
            MariaDBPartitionValue,
        )

        if not self.supports_system_time_partitioning():
            raise UnsupportedFeatureError(self.name, "SYSTEM_TIME partitioning")

        params: list = []
        sql = " PARTITION BY SYSTEM_TIME"

        if isinstance(expr, MariaDBPartitionBySystemTime):
            if expr.interval_quantity is not None and expr.interval_unit is not None:
                if not isinstance(expr.interval_quantity, int) or expr.interval_quantity <= 0:
                    raise TypeError(
                        "interval_quantity must be a positive integer, "
                        f"got {expr.interval_quantity!r}"
                    )
                if not isinstance(expr.interval_unit, str) or not expr.interval_unit.strip():
                    raise TypeError(
                        "interval_unit must be a non-empty string, "
                        f"got {expr.interval_unit!r}"
                    )
                unit = " ".join(expr.interval_unit.strip().upper().split())
                if not unit.replace("_", "").isalpha():
                    raise TypeError(
                        f"interval_unit must be an alphabetic token, got {expr.interval_unit!r}"
                    )
                sql = f"{sql} INTERVAL {expr.interval_quantity} {unit}"
                if expr.starts is not None:
                    starts = expr.starts
                    if isinstance(starts, BaseExpression):
                        starts_sql, starts_params = starts.to_sql()
                    else:
                        starts_sql, starts_params = self.format_partition_value(
                            MariaDBPartitionValue(self, starts)
                        )
                    sql = f"{sql} STARTS {starts_sql}"
                    params.extend(starts_params)
            elif expr.starts is not None:
                raise TypeError("starts requires interval_quantity and interval_unit")

            if expr.auto:
                sql = f"{sql} AUTO"

            if expr.partitions_count is not None:
                if not isinstance(expr.partitions_count, int) or expr.partitions_count <= 0:
                    raise TypeError(
                        "partitions_count must be a positive integer, "
                        f"got {expr.partitions_count!r}"
                    )
                sql = f"{sql} PARTITIONS {expr.partitions_count}"

            partitions = expr.partitions
        else:
            partitions = ()

        return self._append_partition_definitions(sql, params, partitions)

    def render_partition_definition(self, expr: Any) -> Tuple[str, tuple]:
        """Format a MariaDB ``PARTITION ... VALUES ...`` definition."""
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

        params: list = []
        parts = ["PARTITION", self.format_identifier(expr.name)]
        partition_options = expr.options
        if partition_options is not None and not self.supports_partition_definition_options():
            raise UnsupportedFeatureError(self.name, "partition definition options")

        if expr.less_than is not None:
            value_sql_parts = []
            for value in expr.less_than:
                value_sql, value_params = value.to_sql()
                value_sql_parts.append(value_sql)
                params.extend(value_params)
            parts.append(f"VALUES LESS THAN ({', '.join(value_sql_parts)})")
        elif expr.in_values is not None:
            value_sql_parts = []
            for value in expr.in_values:
                from rhosocial.activerecord.backend.expression.bases import BaseExpression

                if isinstance(value, BaseExpression):
                    value_sql, value_params = value.to_sql()
                    value_sql_parts.append(value_sql)
                    params.extend(value_params)
                else:
                    inner_parts = []
                    for inner in value:
                        inner_sql, inner_params = inner.to_sql()
                        inner_parts.append(inner_sql)
                        params.extend(inner_params)
                    value_sql_parts.append(f"({', '.join(inner_parts)})")
            parts.append(f"VALUES IN ({', '.join(value_sql_parts)})")
        else:
            from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
                MariaDBSystemTimePartitionDefinition,
            )

            if not isinstance(expr, MariaDBSystemTimePartitionDefinition):
                raise ValueError(
                    "partition definition requires less_than, in_values, "
                    "or a SYSTEM_TIME kind (HISTORY/CURRENT)"
                )
            kind = expr.kind
            if kind not in {"HISTORY", "CURRENT"}:
                raise ValueError(
                    "partition definition requires less_than, in_values, "
                    "or a SYSTEM_TIME kind (HISTORY/CURRENT)"
                )
            parts.append(kind)

        if partition_options is not None:
            options_sql, options_params = self.render_partition_definition_options(
                partition_options
            )
            if options_sql:
                parts.append(options_sql)
            params.extend(options_params)

        subpartition_defs = expr.subpartitions
        if subpartition_defs:
            if not self.supports_subpartitioning():
                raise UnsupportedFeatureError(self.name, "subpartition definitions")
            sub_parts = []
            for sub_def in subpartition_defs:
                sub_sql, sub_params = self.render_subpartition_definition(sub_def)
                sub_parts.append(sub_sql)
                params.extend(sub_params)
            parts.append(f"({', '.join(sub_parts)})")
        return " ".join(parts), tuple(params)

    def render_partition_definition_options(
        self, expr: Optional["PartitionOptionsExpression"]
    ) -> Tuple[str, tuple]:
        """Format MariaDB partition definition options from an expression node."""
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
        from rhosocial.activerecord.backend.expression.statements import PartitionOptionsExpression

        if not self.supports_partition_definition_options():
            raise UnsupportedFeatureError(self.name, "partition definition options")
        if expr is None:
            return "", ()
        if not isinstance(expr, PartitionOptionsExpression):
            raise TypeError(
                "partition_options must be a PartitionOptionsExpression value, "
                f"got {type(expr).__name__}"
            )

        parts: list = []
        allowed_options = {
            "engine": "ENGINE",
            "comment": "COMMENT",
            "data_directory": "DATA DIRECTORY",
            "index_directory": "INDEX DIRECTORY",
            "max_rows": "MAX_ROWS",
            "min_rows": "MIN_ROWS",
            "tablespace": "TABLESPACE",
        }
        for name, keyword in allowed_options.items():
            value = expr.options.get(name)
            if value is None:
                continue
            if name in {"engine", "tablespace"}:
                if not isinstance(value, str) or not value:
                    raise TypeError(f"{name} option must be a non-empty string")
                parts.append(f"{keyword} {self.format_identifier(value)}")
            elif name in {"comment", "data_directory", "index_directory"}:
                if not isinstance(value, str):
                    raise TypeError(f"{name} option must be a string")
                escaped = self.escape_sql_string(value)
                parts.append(f"{keyword} '{escaped}'")
            elif name in {"max_rows", "min_rows"}:
                if not isinstance(value, int) or value < 0:
                    raise TypeError(f"{name} option must be a non-negative integer")
                parts.append(f"{keyword} {value}")
        return " ".join(parts), ()

    def format_subpartition_clause(self, expr: "MariaDBSubpartitionClause") -> Tuple[str, tuple]:
        """Format ``SUBPARTITION BY {HASH|KEY}(...) SUBPARTITIONS N``.

        Args:
            expr: MariaDBSubpartitionClause with strategy, optional expression,
                optional count.

        Returns:
            Tuple of (SQL string, parameters tuple).

        Raises:
            UnsupportedFeatureError: if subpartitioning is not supported.
            TypeError: if strategy is not a supported subpartition strategy.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

        if not self.supports_subpartitioning():
            raise UnsupportedFeatureError(self.name, "subpartitioning")

        from ..expression.query_parts.partition import MariaDBSubpartitionStrategy

        strategy_value = expr.strategy
        if isinstance(strategy_value, MariaDBSubpartitionStrategy):
            strategy_value = strategy_value.value
        strategy = _normalise_strategy_words(strategy_value)
        if strategy in {"RANGE", "RANGE COLUMNS", "LIST", "LIST COLUMNS"}:
            raise UnsupportedFeatureError(
                self.name,
                f"SUBPARTITION BY {strategy}",
                "MariaDB supports only HASH and KEY subpartitioning.",
            )
        if strategy not in ("HASH", "LINEAR HASH", "KEY", "LINEAR KEY"):
            raise TypeError(f"Unsupported subpartition strategy: {strategy}")

        params: list = []
        key_parts: list = []
        for key in expr.keys:
            key_sql, key_params = key.to_sql()
            key_parts.append(key_sql)
            params.extend(key_params)
        key_str = f" ({', '.join(key_parts)})" if key_parts else ""

        sql = f" SUBPARTITION BY {strategy}{key_str}"
        if expr.count is not None:
            sql = f"{sql} SUBPARTITIONS {expr.count}"
        return sql, tuple(params)

    def render_subpartition_definition(self, expr: Any) -> Tuple[str, tuple]:
        """Format a single ``SUBPARTITION name ...`` clause."""
        if not expr.name or not expr.name.strip():
            raise ValueError("subpartition name must not be empty")
        parts = ["SUBPARTITION", self.format_identifier(expr.name)]
        return " ".join(parts), ()

    def format_partition_max_value(self, expr: "MariaDBPartitionMaxValue") -> Tuple[str, tuple]:
        """Format the ``MAXVALUE`` partition boundary token.

        A boundary token is not a value: it carries no literal and renders as
        the bare word, and it is the piece the server's RANGE grammar gates.
        The capability probe is asked here, before the word is emitted, so a
        server that cannot take it refuses the request rather than receiving
        SQL it will reject.
        """
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

        if not self.supports_partition_value_maxvalue():
            raise UnsupportedFeatureError(self.name, "MAXVALUE partition boundary")
        return "MAXVALUE", ()

    def format_partition_value(self, expr: "MariaDBPartitionValue") -> Tuple[str, tuple]:
        """Format a MariaDB partition boundary value."""
        from datetime import date, datetime
        from decimal import Decimal
        from math import isfinite

        value = expr.value
        if value is None:
            return "NULL", ()
        if isinstance(value, bool):
            raise TypeError("partition value must not be bool")
        if isinstance(value, int):
            return str(value), ()
        if isinstance(value, float):
            if not isfinite(value):
                raise ValueError("partition value float must be finite")
            return repr(value), ()
        if isinstance(value, Decimal):
            if not value.is_finite():
                raise ValueError("partition value Decimal must be finite")
            return str(value), ()
        if isinstance(value, datetime):
            escaped = self.escape_sql_string(value.isoformat(sep=" "))
            return f"'{escaped}'", ()
        if isinstance(value, date):
            escaped = self.escape_sql_string(value.isoformat())
            return f"'{escaped}'", ()
        if isinstance(value, str):
            escaped = self.escape_sql_string(value)
            return f"'{escaped}'", ()
        raise TypeError(
            "partition value must be str, int, float, Decimal, "
            f"date, datetime, or None, got {type(value).__name__}"
        )






    def render_partition_name_list(self, expr: Sequence[str]) -> Tuple[str, tuple]:
        """Format a non-empty partition name list."""
        if not expr:
            raise ValueError("partitions must not be empty")
        return ", ".join(self.format_identifier(partition) for partition in expr), ()








    def format_get_partitions_expression(self, expr: "MariaDBGetPartitionsExpression") -> Tuple[str, tuple]:
        from rhosocial.activerecord.backend.expression import (
            Column,
            ComparisonPredicate,
            FunctionCall,
            Parameter,
            LogicalPredicate,
            OrderByClause,
            QueryStatement,
        )
        from rhosocial.activerecord.backend.expression.objects import Table

        # `information_schema` is a database, so it belongs in the catalog
        # slot: that is the one namespace MariaDB has, and saying so is what
        # makes ``information_schema`.`PARTITIONS`` render from the shared
        # object path rather than from a hardcoded prefix. `from_` takes the
        # object itself, so no row-source adapter is needed.
        partitions = Table(expr.dialect, "PARTITIONS", catalog_name="information_schema")
        query = QueryStatement(
            expr.dialect,
            select=[
                Column(expr.dialect, "PARTITION_NAME", alias="name"),
                Column(expr.dialect, "PARTITION_METHOD", alias="method"),
                Column(expr.dialect, "PARTITION_EXPRESSION", alias="expression"),
                Column(expr.dialect, "PARTITION_DESCRIPTION", alias="description"),
                Column(expr.dialect, "TABLE_ROWS", alias="table_rows"),
                Column(expr.dialect, "DATA_LENGTH", alias="data_length"),
                Column(expr.dialect, "INDEX_LENGTH", alias="index_length"),
            ],
            from_=partitions,
            where=LogicalPredicate(
                expr.dialect,
                "AND",
                ComparisonPredicate(
                    expr.dialect,
                    "=",
                    Column(expr.dialect, "TABLE_SCHEMA"),
                    FunctionCall(expr.dialect, "DATABASE"),
                ),
                ComparisonPredicate(
                    expr.dialect,
                    "=",
                    Column(expr.dialect, "TABLE_NAME"),
                    Parameter(expr.dialect, expr.table_name),
                ),
                Column(expr.dialect, "PARTITION_NAME").is_not_null(),
            ),
            order_by=OrderByClause(expr.dialect, [(Column(expr.dialect, "PARTITION_NAME"), "ASC")]),
        )
        return query.to_sql()
