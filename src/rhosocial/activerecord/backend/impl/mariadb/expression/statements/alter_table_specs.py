# src/rhosocial/activerecord/backend/impl/mariadb/expression/statements/alter_table_specs.py
"""MariaDB ``ALTER TABLE`` algorithm / lock / force specifications.

MariaDB accepts ``ALGORITHM`` and ``LOCK`` as alter specifications, and
``FORCE`` as a rebuild specification::

    ALTER TABLE t FORCE;
    ALTER TABLE t ALGORITHM=INPLACE, LOCK=NONE;
    ALTER TABLE t ALGORITHM=COPY;

These are MariaDB-specific alter specs (not part of the generic alter action
model, which carries a single typed action). The node is owned by this backend
and is never re-exported from core.

The constructor collects parameters and validates nothing; the dialect
formatter owns the value checks, the literal rendering and every refusal.
"""

from typing import Any, Optional, TYPE_CHECKING

from rhosocial.activerecord.backend.expression.bases.bases import BaseExpression

if TYPE_CHECKING:  # pragma: no cover
    from ...dialect import MariaDBDialect

__all__ = [
    "MariaDBAlterTableAlgorithmLockStatement",
    "MariaDBAlterTableOrderByStatement",
]


class MariaDBAlterTableAlgorithmLockStatement(BaseExpression):
    """``ALTER TABLE <table> [FORCE] [, ALGORITHM=...] [, LOCK=...]``.

    Args:
        dialect: The MariaDB dialect, or ``None`` for a later binding.
        table: Target table name.
        algorithm: Algorithm name, e.g. ``"INPLACE"`` or ``"COPY"``.
        lock: Lock mode, e.g. ``"NONE"`` or ``"SHARED"``.
        force: When ``True``, emit the ``FORCE`` rebuild specification.
        if_exists: Render statement-level ``IF EXISTS`` (MariaDB 10.5+).
        nowait: Render ``NOWAIT`` lock-wait modifier (MariaDB 10.3+).
        wait: Render ``WAIT n`` lock-wait modifier (MariaDB 10.3+).
        schema: Optional database name.

    At least one of ``force``, ``algorithm`` or ``lock`` must be supplied.
    """

    def __init__(
        self,
        dialect: Optional["MariaDBDialect"],
        table: str,
        *,
        algorithm: Optional[Any] = None,
        lock: Optional[Any] = None,
        force: bool = False,
        if_exists: bool = False,
        nowait: bool = False,
        wait: Optional[int] = None,
        schema: Optional[str] = None,
    ):
        super().__init__(dialect)
        self.table = table
        self.algorithm = algorithm
        self.lock = lock
        self.force = bool(force)
        self.if_exists = bool(if_exists)
        self.nowait = bool(nowait)
        self.wait = wait
        self.schema = schema

    @property
    def format_method(self) -> str:
        """The dialect formatting method that renders this statement."""
        return "format_mariadb_alter_table_algorithm_lock_statement"


class MariaDBAlterTableOrderByStatement(BaseExpression):
    """``ALTER TABLE <table> ORDER BY <col> [ASC|DESC] [, ...]``.

    Args:
        dialect: The MariaDB dialect, or ``None`` for a later binding.
        table: Target table name.
        columns: Column ordering items. Each item is either a column name
            string or a ``(column_name, direction)`` pair where direction is
            ``"ASC"`` or ``"DESC"``.
        if_exists: Render statement-level ``IF EXISTS`` (MariaDB 10.5+).
        nowait: Render ``NOWAIT`` lock-wait modifier (MariaDB 10.3+).
        wait: Render ``WAIT n`` lock-wait modifier (MariaDB 10.3+).
        schema: Optional database name.
    """

    def __init__(
        self,
        dialect: Optional["MariaDBDialect"],
        table: str,
        *,
        columns: Any,
        if_exists: bool = False,
        nowait: bool = False,
        wait: Optional[int] = None,
        schema: Optional[str] = None,
    ):
        super().__init__(dialect)
        self.table = table
        self.columns = list(columns) if columns is not None else []
        self.if_exists = bool(if_exists)
        self.nowait = bool(nowait)
        self.wait = wait
        self.schema = schema

    @property
    def format_method(self) -> str:
        """The dialect formatting method that renders this statement."""
        return "format_mariadb_alter_table_order_by_statement"
