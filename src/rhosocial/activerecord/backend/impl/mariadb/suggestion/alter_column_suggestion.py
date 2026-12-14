# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/alter_column_suggestion.py
"""MariaDB's per-operation column ALTER suggestions.

MariaDB shares MySQL's in-place column grammar: ``ADD`` and ``DROP`` (both with
their ``IF [NOT] EXISTS`` qualifiers), ``RENAME COLUMN`` from 10.5.2, ``MODIFY``
and the positional form of ``MODIFY``.  Each intent is its own protocol and
method; these answers are the column slice of the legacy aggregate plan.
"""

from __future__ import annotations

from ....expression.statements import (
    AddColumnAction,
    AlterTableStatement,
    DropColumnAction,
    ModifyColumnAction,
    RenameColumnAction,
)
from ....suggestion import (
    AlterAddColumnRequest,
    AlterAddColumnSuggestion,
    AlterDropColumnRequest,
    AlterDropColumnSuggestion,
    AlterModifyColumnRequest,
    AlterModifyColumnSuggestion,
    AlterRenameColumnRequest,
    AlterRenameColumnSuggestion,
    AlterReorderColumnRequest,
    AlterReorderColumnSuggestion,
    AlterStep,
    AlterStepRole,
    AlterTableProperty,
    ChangePointFallback,
    ColumnPositionKind,
)
from ._alter_common import _MariaDBAlterSuggestionBase

__all__ = ["MariaDBAlterColumnSuggestionMixin"]


class MariaDBAlterColumnSuggestionMixin(_MariaDBAlterSuggestionBase):
    """Answer the five column ALTER operations for MariaDB."""

    def suggest_alter_add_column(self, request: AlterAddColumnRequest) -> AlterAddColumnSuggestion:
        """Add one column, with ``IF NOT EXISTS`` where the request asks for it."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterAddColumnSuggestion, request)
        if request.declaration is None:
            return self._refused(
                AlterAddColumnSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="ADD COLUMN needs the column declaration",
                reasons={AlterTableProperty.COLUMNS: "no column declaration was supplied"},
            )
        statement = AlterTableStatement(
            self,
            table,
            AddColumnAction(self, request.declaration, if_not_exists=request.if_not_exists),
        )
        return self._valued(
            AlterAddColumnSuggestion,
            request,
            (
                AlterStep(
                    AlterStepRole.ADD_COLUMN,
                    statement,
                    target=request.declaration.name,
                ),
            ),
            honoured=(
                AlterTableProperty.COLUMNS,
                AlterTableProperty.TRANSACTIONAL,
            ),
            reasons={AlterTableProperty.ORDER: "ADD COLUMN does not apply a column position"},
        )

    def suggest_alter_drop_column(
        self, request: AlterDropColumnRequest
    ) -> AlterDropColumnSuggestion:
        """Drop one column, with ``IF EXISTS`` where the request asks for it."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterDropColumnSuggestion, request)
        if not self.supports_drop_column():
            return self._refused(
                AlterDropColumnSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason="DROP COLUMN is not supported by this server",
            )
        statement = AlterTableStatement(
            self,
            table,
            DropColumnAction(self, request.name, if_exists=request.if_exists),
        )
        return self._valued(
            AlterDropColumnSuggestion,
            request,
            (AlterStep(AlterStepRole.DROP_COLUMN, statement, target=request.name),),
            honoured=(
                AlterTableProperty.COLUMNS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_rename_column(
        self, request: AlterRenameColumnRequest
    ) -> AlterRenameColumnSuggestion:
        """Rename one column; before 10.5.2 the statement does not exist."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterRenameColumnSuggestion, request)
        if not self.supports_rename_column():
            return self._refused(
                AlterRenameColumnSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason=(
                    "RENAME COLUMN needs MariaDB 10.5.2 or later; "
                    "restate the column with CHANGE COLUMN instead"
                ),
            )
        statement = AlterTableStatement(
            self, table, RenameColumnAction(self, request.name, request.new_name)
        )
        return self._valued(
            AlterRenameColumnSuggestion,
            request,
            (AlterStep(AlterStepRole.RENAME_COLUMN, statement, target=request.new_name),),
            honoured=(
                AlterTableProperty.COLUMNS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_modify_column(
        self, request: AlterModifyColumnRequest
    ) -> AlterModifyColumnSuggestion:
        """Redefine one column in place from its new declaration."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterModifyColumnSuggestion, request)
        if request.new_declaration is None:
            return self._refused(
                AlterModifyColumnSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="MODIFY COLUMN needs the new column declaration",
                reasons={AlterTableProperty.COLUMNS: "no new declaration was supplied"},
            )
        statement = AlterTableStatement(
            self, table, ModifyColumnAction(self, request.new_declaration)
        )
        return self._valued(
            AlterModifyColumnSuggestion,
            request,
            (AlterStep(AlterStepRole.MODIFY_COLUMN, statement, target=request.name),),
            honoured=(
                AlterTableProperty.COLUMNS,
                AlterTableProperty.TRANSACTIONAL,
            ),
            requires_data=request.needs_backfill or request.data_change,
        )

    def suggest_alter_reorder_column(
        self, request: AlterReorderColumnRequest
    ) -> AlterReorderColumnSuggestion:
        """Move one column to a typed position by restating its declaration."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterReorderColumnSuggestion, request)
        if request.declaration is None:
            return self._refused(
                AlterReorderColumnSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="REORDER COLUMN needs the column declaration to restate",
                reasons={AlterTableProperty.COLUMNS: "no column declaration was supplied"},
            )
        position = request.position
        first = position is not None and position.kind is ColumnPositionKind.FIRST
        after = (
            position.after
            if position is not None and position.kind is ColumnPositionKind.AFTER
            else None
        )
        statement = AlterTableStatement(
            self,
            table,
            ModifyColumnAction(self, request.declaration, first=first, after_column=after),
        )
        honoured = [AlterTableProperty.COLUMNS, AlterTableProperty.TRANSACTIONAL]
        if position is not None:
            honoured.append(AlterTableProperty.ORDER)
        return self._valued(
            AlterReorderColumnSuggestion,
            request,
            (AlterStep(AlterStepRole.REORDER_COLUMN, statement, target=request.name),),
            honoured=tuple(honoured),
            reasons={AlterTableProperty.ORDER: "no column position was supplied"},
        )
