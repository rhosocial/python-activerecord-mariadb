# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/alter_constraint_suggestion.py
"""MariaDB's per-operation constraint and primary-key ALTER suggestions.

MariaDB adds and drops constraints in place; ``DROP CONSTRAINT`` exists from
10.2.1 and the primary key has its own ``DROP PRIMARY KEY`` spelling.  It has
no ``RENAME CONSTRAINT`` grammar, so that operation is refused by name and
points at a migration.  Each intent is its own protocol and method.
"""

from __future__ import annotations

from ....expression.statements import (
    AddTableConstraintAction,
    AlterTableStatement,
    DropTableConstraintAction,
    TableConstraint,
)
from ....suggestion import (
    AlterAddConstraintRequest,
    AlterAddConstraintSuggestion,
    AlterAddPrimaryKeyRequest,
    AlterAddPrimaryKeySuggestion,
    AlterDropConstraintRequest,
    AlterDropConstraintSuggestion,
    AlterDropPrimaryKeyRequest,
    AlterDropPrimaryKeySuggestion,
    AlterRenameConstraintRequest,
    AlterRenameConstraintSuggestion,
    AlterStep,
    AlterStepRole,
    AlterTableProperty,
    ChangePointFallback,
)
from ._alter_common import _MariaDBAlterSuggestionBase

__all__ = ["MariaDBAlterConstraintSuggestionMixin"]


class MariaDBAlterConstraintSuggestionMixin(_MariaDBAlterSuggestionBase):
    """Answer the five constraint and primary-key ALTER operations."""

    def suggest_alter_add_constraint(
        self, request: AlterAddConstraintRequest
    ) -> AlterAddConstraintSuggestion:
        """Add one table constraint from its declaration."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterAddConstraintSuggestion, request)
        if request.declaration is None:
            return self._refused(
                AlterAddConstraintSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="ADD CONSTRAINT needs the constraint declaration",
                reasons={AlterTableProperty.CONSTRAINTS: "no constraint declaration was supplied"},
            )
        statement = AlterTableStatement(
            self, table, AddTableConstraintAction(self, request.declaration)
        )
        target = (
            request.declaration.name if isinstance(request.declaration, TableConstraint) else None
        )
        return self._valued(
            AlterAddConstraintSuggestion,
            request,
            (
                AlterStep(
                    AlterStepRole.ADD_CONSTRAINT,
                    statement,
                    target=target,
                ),
            ),
            honoured=(
                AlterTableProperty.CONSTRAINTS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_drop_constraint(
        self, request: AlterDropConstraintRequest
    ) -> AlterDropConstraintSuggestion:
        """Drop one constraint by name (a declaration only confirms the name)."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterDropConstraintSuggestion, request)
        if request.name is None:
            return self._refused(
                AlterDropConstraintSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_FIELD,),
                reason="DROP CONSTRAINT needs the constraint name",
                reasons={AlterTableProperty.CONSTRAINTS: "no constraint name was supplied"},
            )
        statement = AlterTableStatement(
            self,
            table,
            DropTableConstraintAction(
                self,
                constraint_name=request.name,
                constraint=request.old_declaration,
            ),
        )
        return self._valued(
            AlterDropConstraintSuggestion,
            request,
            (AlterStep(AlterStepRole.DROP_CONSTRAINT, statement, target=request.name),),
            honoured=(
                AlterTableProperty.CONSTRAINTS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_rename_constraint(
        self, request: AlterRenameConstraintRequest
    ) -> AlterRenameConstraintSuggestion:
        """Refuse: MariaDB's ALTER TABLE grammar has no RENAME CONSTRAINT."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterRenameConstraintSuggestion, request)
        return self._refused(
            AlterRenameConstraintSuggestion,
            request,
            fallbacks=(ChangePointFallback.MIGRATION,),
            reason=(
                "MariaDB cannot rename a constraint in place; "
                "drop and recreate it in a migration"
            ),
            reasons={AlterTableProperty.CONSTRAINTS: "RENAME CONSTRAINT is not supported"},
        )

    def suggest_alter_add_primary_key(
        self, request: AlterAddPrimaryKeyRequest
    ) -> AlterAddPrimaryKeySuggestion:
        """Add the primary key from its declaration."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterAddPrimaryKeySuggestion, request)
        if request.declaration is None:
            return self._refused(
                AlterAddPrimaryKeySuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="ADD PRIMARY KEY needs the key declaration",
                reasons={AlterTableProperty.PRIMARY_KEY: "no primary-key declaration was supplied"},
            )
        statement = AlterTableStatement(
            self, table, AddTableConstraintAction(self, request.declaration)
        )
        return self._valued(
            AlterAddPrimaryKeySuggestion,
            request,
            (AlterStep(AlterStepRole.ADD_CONSTRAINT, statement, target="primary_key"),),
            honoured=(
                AlterTableProperty.PRIMARY_KEY,
                AlterTableProperty.CONSTRAINTS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_drop_primary_key(
        self, request: AlterDropPrimaryKeyRequest
    ) -> AlterDropPrimaryKeySuggestion:
        """Drop the primary key; without a name the engine's ``PRIMARY`` is used."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterDropPrimaryKeySuggestion, request)
        if request.name is not None:
            address = request.name
        elif request.old_declaration is not None:
            address = None
        else:
            address = "PRIMARY"
        statement = AlterTableStatement(
            self,
            table,
            DropTableConstraintAction(
                self, constraint_name=address, constraint=request.old_declaration
            ),
        )
        return self._valued(
            AlterDropPrimaryKeySuggestion,
            request,
            (
                AlterStep(
                    AlterStepRole.DROP_CONSTRAINT,
                    statement,
                    target=address or "primary_key",
                ),
            ),
            honoured=(
                AlterTableProperty.PRIMARY_KEY,
                AlterTableProperty.CONSTRAINTS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )
