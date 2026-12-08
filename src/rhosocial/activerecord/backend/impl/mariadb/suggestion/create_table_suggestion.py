# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/create_table_suggestion.py
"""MariaDB's CREATE TABLE declaration suggestion."""

from __future__ import annotations

from ....expression.objects import Table
from ....suggestion import (
    CreateTableSuggestion,
    PartitionProperty,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableStep,
    TableStepRole,
    chain_advisories,
    comment_statements,
    create_index_statements,
    create_table_steps,
    failure_policy,
    generated_key_object,
    has_plan_facts,
    partition_property_reports,
    supplied_properties,
)
from ....suggestion.protocols import GeneratedKeySuggestionSupport

__all__ = ["MariaDBCreateTableSuggestionMixin"]


class MariaDBCreateTableSuggestionMixin:
    """Absorb a table declaration into MariaDB's implicit-commit CREATE TABLE."""

    #: MariaDB accepts foreign keys inside CREATE TABLE, and its partition
    #: clause is part of the same statement, so neither role becomes a
    #: separate step.
    defers_foreign_keys = False

    def suggest_create_table(self, request) -> CreateTableSuggestion:
        table = request.table
        supported = isinstance(table, Table) and self.supports_create_table()
        partition_names = {str(item) for item in PartitionProperty}
        reports = partition_property_reports(
            request.requested,
            ((PartitionProperty.TABLE,) if isinstance(table, Table) else ())
            + supplied_properties(request),
            {
                name: (
                    "CREATE TABLE needs an expression Table reference"
                    if str(name) in partition_names
                    else "the requested CREATE TABLE property was not supplied"
                )
                for name in request.requested
            },
        )
        transactional = self.supports_transactional_ddl()
        steps = ()
        layout = None
        generated_key = None
        if supported and has_plan_facts(request):
            layout = self.suggest_create_table_layout()
            generated_key_request = getattr(request, "generated_key", None)
            if (
                generated_key_request is not None
                and isinstance(self, GeneratedKeySuggestionSupport)
            ):
                generated_key = self.suggest_generated_key(generated_key_request)
            comments = getattr(request, "comments", None)
            indexes = tuple(getattr(request, "indexes", ()) or ())
            steps = create_table_steps(
                inline_index=layout.inline_index,
                inline_comment=layout.inline_comment,
                index_count=len(indexes),
                comment_count=(
                    (1 if getattr(comments, "table", False) else 0)
                    + len(getattr(comments, "columns", ()))
                ),
                index_statements=create_index_statements(self, table, indexes),
                comment_statements=comment_statements(self, table, comments),
                generated_key_object=generated_key_object(self, generated_key),
            )
            # A sequence-backed key is a pre-step even when the caller has not
            # named the sequence yet: the role is planned, the statement is the
            # consumer's to materialise.
            sequence = getattr(generated_key, "sequence", None)
            if (
                sequence is not None
                and sequence.create
                and not any(
                    step.role is TableStepRole.GENERATED_KEY_OBJECT for step in steps
                )
            ):
                steps = (
                    TableStep(TableStepRole.GENERATED_KEY_OBJECT, target=sequence.owned_by),
                ) + steps
        step_count = len(steps) if steps else 1
        single_table_step = len(steps) == 1 and steps[0].role is TableStepRole.TABLE
        return CreateTableSuggestion(
            status=(
                SuggestionAnswerStatus.SATISFIED
                if supported
                else SuggestionAnswerStatus.REFUSED
            ),
            state=SuggestionValueState.ABSORBED if supported else SuggestionValueState.ABSENT,
            inline=supported and (not steps or single_table_step),
            transactional_ddl=transactional,
            property_reports=reports,
            steps=steps,
            failure_policy=failure_policy(transactional, step_count),
            advisories=chain_advisories(transactional, step_count),
            layout=layout,
            generated_key=generated_key,
            partition=getattr(request, "partition", None),
        )
