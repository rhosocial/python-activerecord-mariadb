# src/rhosocial/activerecord/backend/impl/mariadb/mixins/set_type.py
"""MariaDB SET type mixin.

MariaDB SET type features:
- String object with zero or more values from predefined list
- Stored as integer (bit flags) internally
- Maximum 64 members
- Supports FIND_IN_SET, LIKE operations
- Automatically sorted on storage
"""
from typing import List, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.impl.mariadb.expression.value_types import (
        MariaDBSetLiteralExpression,
        MariaDBFindInSetExpression,
        MariaDBSetContainsExpression,
    )


class MariaDBSetTypeMixin:
    """MariaDB SET type implementation.

    MariaDB SET type features:
    - String object with zero or more values from predefined list
    - Stored as integer (bit flags) internally
    - Maximum 64 members
    - Supports FIND_IN_SET, LIKE operations
    - Automatically sorted on storage

    Version Requirements:
    - All MariaDB versions
    """
    # One master switch gates the whole group; the validator reads it.
    __capability_gate__ = True

    def supports_set_type(self) -> bool:
        """MariaDB supports SET type in all versions."""
        return True

    def validate_set_type_gate(self) -> bool:
        """Gate for the ``set_type`` group, read from its master switch."""
        return self.supports_set_type()

    def format_set_literal_expression(
        self,
        expr: "MariaDBSetLiteralExpression",
    ) -> Tuple[str, tuple]:
        """Format a :class:`MariaDBSetLiteralExpression` node."""
        if not self.validate_set_type_gate():
            raise UnsupportedFeatureError(self.name, "SET type")
        values = expr.values
        column_values = expr.column_values

        if len(values) > 64:
            raise ValueError("MariaDB SET type supports maximum 64 members")

        if column_values is not None:
            invalid_values = [v for v in values if v not in column_values]
            if invalid_values:
                raise ValueError(
                    f"Invalid SET values: {invalid_values}. "
                    f"Allowed values: {column_values}"
                )

        if not values:
            sql = "'"
            if expr.alias:
                sql = f"{sql} AS {self.format_identifier(expr.alias)}"
            return sql, ()

        sorted_values = sorted(values)
        literal = ','.join(sorted_values)
        sql = f"{self.p()}"
        if expr.alias:
            sql = f"{sql} AS {self.format_identifier(expr.alias)}"
        return sql, (literal,)

    def format_find_in_set_expression(
        self,
        expr: "MariaDBFindInSetExpression",
    ) -> Tuple[str, tuple]:
        """Format a :class:`MariaDBFindInSetExpression` node."""
        if not self.validate_set_type_gate():
            raise UnsupportedFeatureError(self.name, "SET type")
        sql = f"FIND_IN_SET({self.p()}, {self.format_identifier(expr.set_column)}) > 0"
        if expr.alias:
            sql = f"{sql} AS {self.format_identifier(expr.alias)}"
        return sql, (expr.value,)

    def format_set_contains_expression(
        self,
        expr: "MariaDBSetContainsExpression",
    ) -> Tuple[str, tuple]:
        """Format a :class:`MariaDBSetContainsExpression` node."""
        if not self.validate_set_type_gate():
            raise UnsupportedFeatureError(self.name, "SET type")
        conditions = []
        params: List[str] = []

        for value in expr.values:
            conditions.append(f"FIND_IN_SET({self.p()}, {self.format_identifier(expr.column)}) > 0")
            params.append(value)

        sql = " AND ".join(conditions)
        if expr.alias:
            sql = f"{sql} AS {self.format_identifier(expr.alias)}"
        return sql, tuple(params)


__all__ = ['MariaDBSetTypeMixin']