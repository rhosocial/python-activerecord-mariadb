# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/drop_table_suggestion.py
"""MariaDB's DROP TABLE suggestion."""

from __future__ import annotations

from ....expression.objects import Sequence, Table
from ....expression.statements import DropSequenceStatement, DropTableStatement
from ....suggestion import (
    ChangePointFallback,
    DropTableRequest,
    DropTableSuggestion,
    PartitionProperty,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableStepRole,
    chain_advisories,
    dependent_constraint_statements,
    drop_table_steps,
    failure_policy,
    has_plan_facts,
    partition_property_reports,
    sequence_dispositions,
    supplied_properties,
)

__all__ = ["MariaDBDropTableSuggestionMixin"]


class MariaDBDropTableSuggestionMixin:
    """Render the supplied table reference as one inline DROP TABLE statement."""

    def suggest_drop_table(self, request: DropTableRequest) -> DropTableSuggestion:
        # The partition table-drop adapter reuses this method with a
        # PartitionTableDropRequest, so facts only DropTableRequest declares
        # are read behind an isinstance branch.
        table = request.table
        if isinstance(request, DropTableRequest):
            if_exists = request.if_exists
            cascade = request.cascade
            restrict = request.restrict
            purge = request.purge
            owned_sequences = tuple(request.owned_sequences or ())
            external_sequences = tuple(request.external_sequences or ())
        else:
            if_exists = cascade = restrict = purge = False
            owned_sequences = external_sequences = ()
        statement = (
            DropTableStatement(
                self,
                table,
                if_exists=if_exists,
                cascade=cascade,
                restrict=restrict,
                purge=purge,
            )
            if isinstance(table, Table)
            else None
        )
        supported = statement is not None and self.supports_drop_table()
        partition_names = {str(item) for item in PartitionProperty}
        reports = partition_property_reports(
            request.requested,
            ((PartitionProperty.TABLE,) if table is not None else ())
            + supplied_properties(request),
            {
                name: (
                    "DROP TABLE needs an expression Table reference"
                    if str(name) in partition_names
                    else "the requested DROP TABLE property was not supplied"
                )
                for name in request.requested
            },
        )
        transactional = self.supports_transactional_ddl()
        dispositions = (
            sequence_dispositions(self, owned_sequences, external_sequences) if supported else ()
        )
        steps = ()
        if supported and has_plan_facts(request):
            dependent = (
                tuple(request.inbound_foreign_keys or ())
                if isinstance(request, DropTableRequest)
                else ()
            )
            # DROP SEQUENCE exists from MariaDB 10.3; below that the step keeps
            # naming the sequence but carries no statement the server rejects.
            droppable = self.supports_drop_sequence()
            sequences = tuple(
                (
                    name,
                    (DropSequenceStatement(self, Sequence(self, name)) if droppable else None),
                )
                for name in external_sequences
            )
            steps = drop_table_steps(
                dependent_constraints=dependent,
                dependent_statements=dependent_constraint_statements(self, dependent),
                table_statement=statement,
                sequences=sequences,
            )
        step_count = len(steps) if steps else 1
        single_table_step = len(steps) == 1 and steps[0].role is TableStepRole.TABLE
        statements = (
            tuple(step.statement for step in steps if step.statement is not None)
            if steps
            else ((statement,) if supported else ())
        )
        return DropTableSuggestion(
            status=(
                SuggestionAnswerStatus.SATISFIED if supported else SuggestionAnswerStatus.REFUSED
            ),
            state=SuggestionValueState.VALUED if supported else SuggestionValueState.ABSENT,
            statements=statements,
            inline=supported and (not steps or single_table_step),
            transactional_ddl=transactional,
            property_reports=reports,
            steps=steps,
            failure_policy=failure_policy(transactional, step_count),
            advisories=chain_advisories(transactional, step_count),
            alternatives=(() if supported else (ChangePointFallback.SUPPLY_DECLARATION,)),
            reason=("" if supported else "DROP TABLE needs an expression Table reference"),
            owned_sequences=owned_sequences,
            external_sequences=external_sequences,
            sequence_dispositions=dispositions,
        )
