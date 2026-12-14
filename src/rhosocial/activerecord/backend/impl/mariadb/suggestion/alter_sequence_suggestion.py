# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/alter_sequence_suggestion.py
"""MariaDB's per-operation sequence ALTER suggestions.

Standalone sequences exist from MariaDB 10.3.  Create and drop are native;
altering a sequence is expressed as ``DROP`` + ``CREATE`` under the target
name, which is the composition the legacy aggregate plan used.  Each intent is
its own protocol and method, and each checks the version's own probe.
"""

from __future__ import annotations

from ....expression.objects import Sequence
from ....expression.statements import CreateSequenceStatement, DropSequenceStatement
from ....suggestion import (
    AlterAlterSequenceRequest,
    AlterAlterSequenceSuggestion,
    AlterCreateSequenceRequest,
    AlterCreateSequenceSuggestion,
    AlterDropSequenceRequest,
    AlterDropSequenceSuggestion,
    AlterStep,
    AlterStepRole,
    AlterTableProperty,
    ChangePointFallback,
)
from ._alter_common import _MariaDBAlterSuggestionBase

__all__ = ["MariaDBAlterSequenceSuggestionMixin"]


class MariaDBAlterSequenceSuggestionMixin(_MariaDBAlterSuggestionBase):
    """Answer the three sequence ALTER operations for MariaDB."""

    def suggest_alter_create_sequence(
        self, request: AlterCreateSequenceRequest
    ) -> AlterCreateSequenceSuggestion:
        """Create a sequence by name; an unnamed create has no statement."""
        if not self.supports_create_sequence():
            return self._refused(
                AlterCreateSequenceSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason="sequences need MariaDB 10.3 or later",
            )
        if not request.name:
            return self._refused(
                AlterCreateSequenceSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_FIELD,),
                reason="CREATE SEQUENCE needs the sequence name",
                reasons={AlterTableProperty.SEQUENCES: "no sequence name was supplied"},
            )
        statement = CreateSequenceStatement(
            self, Sequence(self, request.name), owned_by=request.owned_by
        )
        return self._valued(
            AlterCreateSequenceSuggestion,
            request,
            (AlterStep(AlterStepRole.SEQUENCE_CREATE, statement, target=request.name),),
            honoured=(
                AlterTableProperty.SEQUENCES,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_drop_sequence(
        self, request: AlterDropSequenceRequest
    ) -> AlterDropSequenceSuggestion:
        """Drop a sequence by name, with ``IF EXISTS`` where asked."""
        if not self.supports_drop_sequence():
            return self._refused(
                AlterDropSequenceSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason="sequences need MariaDB 10.3 or later",
            )
        statement = DropSequenceStatement(
            self, Sequence(self, request.name), if_exists=request.if_exists
        )
        return self._valued(
            AlterDropSequenceSuggestion,
            request,
            (AlterStep(AlterStepRole.SEQUENCE_DROP, statement, target=request.name),),
            honoured=(
                AlterTableProperty.SEQUENCES,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )

    def suggest_alter_alter_sequence(
        self, request: AlterAlterSequenceRequest
    ) -> AlterAlterSequenceSuggestion:
        """Change a sequence by dropping it and recreating it under its target name."""
        if not self.supports_alter_sequence():
            return self._refused(
                AlterAlterSequenceSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason="sequences need MariaDB 10.3 or later",
            )
        target = request.new_name or request.name
        steps = (
            AlterStep(
                AlterStepRole.SEQUENCE_DROP,
                DropSequenceStatement(self, Sequence(self, request.name)),
                target=request.name,
            ),
            AlterStep(
                AlterStepRole.SEQUENCE_CREATE,
                CreateSequenceStatement(self, Sequence(self, target)),
                target=target,
            ),
        )
        return self._valued(
            AlterAlterSequenceSuggestion,
            request,
            steps,
            honoured=(
                AlterTableProperty.SEQUENCES,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )
