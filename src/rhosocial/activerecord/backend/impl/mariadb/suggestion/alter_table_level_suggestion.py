# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/alter_table_level_suggestion.py
"""MariaDB's table-level ALTER suggestions: partition, options and rename.

Table options are MariaDB's own ``ALTER TABLE ... <option>`` grammar, formatted
from the typed options declaration.  A partition change is answered by the
partition suggestion family, not here, so this operation refuses and points at
a migration until the request carries a per-operation partition request.
``RENAME TABLE`` is version-independent on MariaDB.
"""

from __future__ import annotations

from ....expression.statements import AlterTableStatement, RenameTableAction
from ....suggestion import (
    AlterPartitionRequest,
    AlterPartitionSuggestion,
    AlterRenameTableRequest,
    AlterRenameTableSuggestion,
    AlterStep,
    AlterStepRole,
    AlterTableOptionsRequest,
    AlterTableOptionsSuggestion,
    AlterTableProperty,
    ChangePointFallback,
)
from ..expression.statements.alter_table_options import MariaDBAlterTableOptionsStatement
from ..expression.statements.table_options import MariaDBCreateTableOptions
from ._alter_common import _MariaDBAlterSuggestionBase

__all__ = ["MariaDBAlterTableLevelSuggestionMixin"]


class MariaDBAlterTableLevelSuggestionMixin(_MariaDBAlterSuggestionBase):
    """Answer the partition, table-options and rename-table ALTER operations."""

    def suggest_alter_partition(self, request: AlterPartitionRequest) -> AlterPartitionSuggestion:
        """Refuse a partition change: the partition family owns that answer."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterPartitionSuggestion, request)
        return self._refused(
            AlterPartitionSuggestion,
            request,
            fallbacks=(ChangePointFallback.MIGRATION,),
            reason=(
                "partition maintenance is answered by the partition suggestion "
                "family, not by a table ALTER placeholder"
            ),
            reasons={AlterTableProperty.PARTITION: "no partition statement is planned here"},
        )

    def suggest_alter_table_options(
        self, request: AlterTableOptionsRequest
    ) -> AlterTableOptionsSuggestion:
        """Format the typed options declaration as MariaDB's ALTER grammar."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterTableOptionsSuggestion, request)
        new = request.new
        if not isinstance(new, MariaDBCreateTableOptions):
            return self._refused(
                AlterTableOptionsSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="the new table options declaration was not supplied",
                reasons={
                    AlterTableProperty.TABLE_OPTIONS: "no typed options declaration was supplied"
                },
            )
        kwargs = {}
        if new.engine is not None:
            kwargs["engine"] = new.engine
        if new.charset is not None:
            kwargs["charset"] = new.charset
        if new.collate is not None:
            kwargs["collate"] = new.collate
        if new.row_format is not None:
            kwargs["row_format"] = new.row_format
        if new.auto_increment is not None:
            kwargs["auto_increment"] = new.auto_increment
        if new.comment is not None:
            kwargs["comment"] = new.comment
        if not kwargs:
            return self._refused(
                AlterTableOptionsSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="the new table options declaration carries no option",
                reasons={AlterTableProperty.TABLE_OPTIONS: "the declaration is empty"},
            )
        statement = MariaDBAlterTableOptionsStatement(self, table.name, **kwargs)
        return self._valued(
            AlterTableOptionsSuggestion,
            request,
            (AlterStep(AlterStepRole.TABLE_OPTIONS, statement, target=table.name),),
            honoured=(
                AlterTableProperty.TABLE_OPTIONS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_rename_table(
        self, request: AlterRenameTableRequest
    ) -> AlterRenameTableSuggestion:
        """Rename the table; every later step would address the old name."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterRenameTableSuggestion, request)
        if not self.supports_rename_table():
            return self._refused(
                AlterRenameTableSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason="RENAME TABLE is not supported by this server",
            )
        statement = AlterTableStatement(
            self, table, RenameTableAction(self, table.name, request.new_name)
        )
        return self._valued(
            AlterRenameTableSuggestion,
            request,
            (
                AlterStep(
                    AlterStepRole.RENAME_TABLE,
                    statement,
                    target=request.new_name,
                ),
            ),
            honoured=(
                AlterTableProperty.TABLE,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )
