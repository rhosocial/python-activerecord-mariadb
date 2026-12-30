# src/rhosocial/activerecord/backend/impl/mariadb/protocols/set_type.py
"""MariaDB SET type protocol."""

from typing import TYPE_CHECKING, Protocol, Tuple, runtime_checkable

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.impl.mariadb.expression.value_types.set_type import (
        MariaDBFindInSetExpression,
        MariaDBSetContainsExpression,
        MariaDBSetLiteralExpression,
    )


@runtime_checkable
class MariaDBSetTypeSupport(Protocol):
    """MariaDB SET type protocol.

    Feature Source: MariaDB native (not SQL standard)

    MariaDB SET features:
    - String object with zero or more values from predefined list
    - Stored as integer (bit flags) internally
    - Maximum 64 members
    - Supports FIND_IN_SET, LIKE operations
    - Automatically sorted on storage

    Official Documentation:
    - SET Type: https://mariadb.com/kb/en/set-data-type/

    Version Requirements:
    - All MariaDB versions
    """

    def supports_set_type(self) -> bool:
        """Whether SET type is supported."""
        ...

    def format_set_literal_expression(
        self,
        expr: "MariaDBSetLiteralExpression",
    ) -> Tuple[str, tuple]:
        """Format a SET literal expression.

        Args:
            expr: MariaDBSetLiteralExpression instance

        Returns:
            Tuple of (SQL string, parameters tuple)
        """
        ...

    def format_find_in_set_expression(
        self,
        expr: "MariaDBFindInSetExpression",
    ) -> Tuple[str, tuple]:
        """Format a FIND_IN_SET expression.

        Args:
            expr: MariaDBFindInSetExpression instance

        Returns:
            Tuple of (SQL string, parameters tuple)
        """
        ...

    def format_set_contains_expression(
        self,
        expr: "MariaDBSetContainsExpression",
    ) -> Tuple[str, tuple]:
        """Format a SET contains check expression.

        Args:
            expr: MariaDBSetContainsExpression instance

        Returns:
            Tuple of (SQL string, parameters tuple)
        """
        ...
