# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/alter_index_suggestion.py
"""MariaDB's per-operation index ALTER suggestions.

MariaDB alters indexes in place: ``ADD INDEX`` and ``DROP INDEX`` are part of
``ALTER TABLE``, and ``RENAME INDEX`` is its own form from 10.5.3.  Each intent
is its own protocol and method; the version-gated rename is refused by name
below the floor rather than answered with a statement the grammar lacks.
"""

from __future__ import annotations

from ....expression.objects import Index
from ....expression.statements import (
    AddIndexAction,
    AlterTableStatement,
    DropIndexAction,
)
from ....suggestion import (
    AlterAddIndexRequest,
    AlterAddIndexSuggestion,
    AlterDropIndexRequest,
    AlterDropIndexSuggestion,
    AlterRenameIndexRequest,
    AlterRenameIndexSuggestion,
    AlterStep,
    AlterStepRole,
    AlterTableProperty,
    ChangePointFallback,
)
from ..expression.statements.rename_index import MariaDBRenameIndexStatement
from ._alter_common import _MariaDBAlterSuggestionBase

__all__ = ["MariaDBAlterIndexSuggestionMixin"]


class MariaDBAlterIndexSuggestionMixin(_MariaDBAlterSuggestionBase):
    """Answer the three index ALTER operations for MariaDB."""

    def suggest_alter_add_index(self, request: AlterAddIndexRequest) -> AlterAddIndexSuggestion:
        """Add one index from its declaration."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterAddIndexSuggestion, request)
        if request.declaration is None:
            return self._refused(
                AlterAddIndexSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="ADD INDEX needs the index declaration",
                reasons={AlterTableProperty.INDEXES: "no index declaration was supplied"},
            )
        if not self.supports_create_index():
            return self._refused(
                AlterAddIndexSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason="CREATE INDEX is not supported by this server",
            )
        statement = AlterTableStatement(self, table, AddIndexAction(self, request.declaration))
        return self._valued(
            AlterAddIndexSuggestion,
            request,
            (
                AlterStep(
                    AlterStepRole.ADD_INDEX,
                    statement,
                    target=request.declaration.name,
                ),
            ),
            honoured=(
                AlterTableProperty.INDEXES,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_drop_index(self, request: AlterDropIndexRequest) -> AlterDropIndexSuggestion:
        """Drop one index by name, with ``IF EXISTS`` where asked."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterDropIndexSuggestion, request)
        if not self.supports_drop_index():
            return self._refused(
                AlterDropIndexSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason="DROP INDEX is not supported by this server",
            )
        statement = AlterTableStatement(
            self,
            table,
            DropIndexAction(self, Index(self, request.name), if_exists=request.if_exists),
        )
        return self._valued(
            AlterDropIndexSuggestion,
            request,
            (AlterStep(AlterStepRole.DROP_INDEX, statement, target=request.name),),
            honoured=(
                AlterTableProperty.INDEXES,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_rename_index(
        self, request: AlterRenameIndexRequest
    ) -> AlterRenameIndexSuggestion:
        """Rename one index natively; the form exists from MariaDB 10.5.3."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterRenameIndexSuggestion, request)
        if not self.supports_rename_index():
            return self._refused(
                AlterRenameIndexSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason=(
                    "RENAME INDEX needs MariaDB 10.5.3 or later; "
                    "drop and recreate the index instead"
                ),
            )
        statement = MariaDBRenameIndexStatement(
            self,
            table,
            Index(self, request.name),
            Index(self, request.new_name),
        )
        return self._valued(
            AlterRenameIndexSuggestion,
            request,
            (AlterStep(AlterStepRole.ADD_INDEX, statement, target=request.new_name),),
            honoured=(
                AlterTableProperty.INDEXES,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )
