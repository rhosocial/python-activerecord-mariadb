# src/rhosocial/activerecord/backend/impl/mariadb/expression/statements/dml.py
"""MariaDB-specific DML expression classes."""

from typing import TYPE_CHECKING, Optional

from rhosocial.activerecord.backend.expression.statements import InsertStatement

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.dialect import SQLDialectBase
    from rhosocial.activerecord.backend.expression.query_parts.partition_selection import (
        PartitionSelection,
    )


class MariaDBInsertExpression(InsertStatement):
    """A MariaDB INSERT statement extending the generic one.

    MariaDB supports ``REPLACE INTO`` and ``INSERT IGNORE`` which have no
    direct generic equivalent and different semantics from other backends. The
    flags live here as typed fields and are formatted by the MariaDB
    ``format_insert_statement`` override.
    """

    def __init__(
        self,
        dialect: "SQLDialectBase",
        into,
        source,
        columns=None,
        *,
        on_conflict=None,
        returning=None,
        partition: Optional["PartitionSelection"] = None,
        replace: bool = False,
        ignore: bool = False,
    ):
        super().__init__(
            dialect,
            into=into,
            source=source,
            columns=columns,
            on_conflict=on_conflict,
            returning=returning,
            partition=partition,
        )
        self.replace = replace
        self.ignore = ignore


__all__ = [
    "MariaDBInsertExpression",
]
