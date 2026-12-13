# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/alter_table_suggestion.py
"""MariaDB's ALTER TABLE plan.

MariaDB shares MySQL's in-place column/index/constraint grammar and table
options, and adds a standalone sequence object.  Its DDL commits each statement
on its own, so a multi-step chain is ``STOP_AND_REPORT`` with the usual
advisories, never ``ATOMIC``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ....expression.objects import Index, Sequence, Table
from ....suggestion import (
    AlterStep,
    AlterStepRole,
    AlterTableSuggestion,
    ChangePointFallback,
    ColumnPositionKind,
    CommentTarget,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableObjectOperation,
    chain_advisories,
    dialect_transactional_ddl,
    failure_policy,
    suggestion_property_reports,
)
from ..expression.statements.table_options import MariaDBCreateTableOptions
from ..expression.statements.alter_table_options import MariaDBAlterTableOptionsStatement

if TYPE_CHECKING:  # pragma: no cover
    from ....suggestion import AlterTableRequest, CommentChangeShape

__all__ = ["MariaDBAlterTableSuggestionMixin"]


class MariaDBAlterTableSuggestionMixin:
    """Answer MariaDB's in-place ALTER chain, or the route it needs instead."""

    def suggest_alter_table(self, request: "AlterTableRequest") -> AlterTableSuggestion:
        if not isinstance(request.table, Table):
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="ALTER TABLE needs an expression Table reference",
            )

        from ....expression.statements import (
            AddColumnAction,
            AddIndexAction,
            AddTableConstraintAction,
            AlterTableStatement,
            ChangeColumnAction,
            CreateSequenceStatement,
            DropColumnAction,
            DropIndexAction,
            DropSequenceStatement,
            DropTableConstraintAction,
            ModifyColumnAction,
            RenameColumnAction,
            RenameTableAction,
        )

        table = request.table
        sequence_create = []
        drops = []
        changes = []
        additions = []
        options = []
        partition = []
        sequence_drop = []
        rename = []

        table_comment = self._table_comment(request.comments)
        table_options = self._table_options_statement(request, table_comment)
        if request.table_options is not None and table_options is None:
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="the new table options declaration was not supplied",
            )
        if table_options is not None:
            options.append(AlterStep(AlterStepRole.TABLE_OPTIONS, table_options))

        for sequence in request.sequences:
            target = sequence.new_name or sequence.name
            if sequence.operation is TableObjectOperation.DROP:
                sequence_drop.append(
                    AlterStep(
                        AlterStepRole.SEQUENCE_DROP,
                        DropSequenceStatement(self, Sequence(self, sequence.name)),
                        target=sequence.name,
                    )
                )
            elif sequence.operation is TableObjectOperation.CREATE:
                statement = None
                if sequence.name:
                    statement = CreateSequenceStatement(self, Sequence(self, sequence.name))
                sequence_create.append(
                    AlterStep(AlterStepRole.SEQUENCE_CREATE, statement, target=target)
                )
            else:
                sequence_drop.append(
                    AlterStep(
                        AlterStepRole.SEQUENCE_DROP,
                        DropSequenceStatement(self, Sequence(self, sequence.name)),
                        target=sequence.name,
                    )
                )
                statement = None
                if target:
                    statement = CreateSequenceStatement(self, Sequence(self, target))
                sequence_create.append(
                    AlterStep(AlterStepRole.SEQUENCE_CREATE, statement, target=target)
                )

        commented_columns = {
            column.name for column in request.comments if column.target is CommentTarget.COLUMN
        }
        for column in request.columns:
            if column.operation is TableObjectOperation.DROP:
                drops.append(
                    AlterStep(
                        AlterStepRole.DROP_COLUMN,
                        AlterTableStatement(self, table, DropColumnAction(self, column.name)),
                        target=column.name,
                    )
                )
            elif column.operation is TableObjectOperation.RENAME:
                statement = None
                if self.supports_rename_column():
                    statement = AlterTableStatement(
                        self,
                        table,
                        RenameColumnAction(
                            self,
                            old_name=column.name,
                            new_name=column.new_name,
                        ),
                    )
                elif column.new_declaration is not None:
                    statement = AlterTableStatement(
                        self,
                        table,
                        ChangeColumnAction(
                            self,
                            old_name=column.name,
                            column=column.new_declaration,
                        ),
                    )
                changes.append(
                    AlterStep(AlterStepRole.RENAME_COLUMN, statement, target=column.new_name)
                )
            elif column.operation is TableObjectOperation.CREATE:
                statement = None
                if column.new_declaration is not None:
                    statement = AlterTableStatement(
                        self,
                        table,
                        AddColumnAction(self, column.new_declaration),
                    )
                additions.append(AlterStep(AlterStepRole.ADD_COLUMN, statement, target=column.name))
            elif column.operation is TableObjectOperation.REORDER:
                statement = None
                if column.new_declaration is not None:
                    position = column.position
                    first = position is not None and position.kind is ColumnPositionKind.FIRST
                    after = (
                        position.after
                        if position is not None and position.kind is ColumnPositionKind.AFTER
                        else None
                    )
                    statement = AlterTableStatement(
                        self,
                        table,
                        ModifyColumnAction(
                            self,
                            column.new_declaration,
                            first=first,
                            after_column=after,
                        ),
                    )
                changes.append(
                    AlterStep(AlterStepRole.REORDER_COLUMN, statement, target=column.name)
                )
            else:
                statement = None
                if column.new_declaration is not None:
                    statement = AlterTableStatement(
                        self,
                        table,
                        ModifyColumnAction(self, column.new_declaration),
                    )
                changes.append(
                    AlterStep(AlterStepRole.MODIFY_COLUMN, statement, target=column.name)
                )

        column_comment_steps = []
        for comment in request.comments:
            if comment.target is CommentTarget.TABLE:
                continue
            if comment.column in commented_columns:
                continue
            column_comment_steps.append(AlterStep(AlterStepRole.COMMENT, target=comment.column))

        for index in request.indexes:
            if index.operation is TableObjectOperation.DROP:
                drops.append(
                    AlterStep(
                        AlterStepRole.DROP_INDEX,
                        AlterTableStatement(
                            self, table, DropIndexAction(self, Index(self, index.name))
                        ),
                        target=index.name,
                    )
                )
                continue
            if index.operation in (
                TableObjectOperation.ALTER,
                TableObjectOperation.RENAME,
            ):
                drops.append(
                    AlterStep(
                        AlterStepRole.DROP_INDEX,
                        AlterTableStatement(
                            self, table, DropIndexAction(self, Index(self, index.name))
                        ),
                        target=index.name,
                    )
                )
            statement = None
            if index.declaration is not None:
                statement = AlterTableStatement(
                    self, table, AddIndexAction(self, index.declaration)
                )
            additions.append(
                AlterStep(AlterStepRole.ADD_INDEX, statement, target=index.new_name or index.name)
            )

        for constraint in request.constraints:
            target = constraint.name or str(constraint.kind)
            if constraint.operation is TableObjectOperation.DROP:
                drops.append(
                    AlterStep(
                        AlterStepRole.DROP_CONSTRAINT,
                        AlterTableStatement(
                            self,
                            table,
                            DropTableConstraintAction(
                                self,
                                constraint_name=constraint.name,
                                constraint=constraint.old_declaration,
                            ),
                        ),
                        target=target,
                    )
                )
                continue
            if constraint.operation in (
                TableObjectOperation.ALTER,
                TableObjectOperation.RENAME,
            ):
                drops.append(
                    AlterStep(
                        AlterStepRole.DROP_CONSTRAINT,
                        AlterTableStatement(
                            self,
                            table,
                            DropTableConstraintAction(
                                self,
                                constraint_name=constraint.name,
                                constraint=constraint.old_declaration,
                            ),
                        ),
                        target=target,
                    )
                )
            statement = None
            if constraint.declaration is not None:
                statement = AlterTableStatement(
                    self, table, AddTableConstraintAction(self, constraint.declaration)
                )
            additions.append(
                AlterStep(
                    AlterStepRole.ADD_CONSTRAINT,
                    statement,
                    target=constraint.new_name or target,
                )
            )

        if request.primary_key is not None:
            primary = request.primary_key
            target = primary.name or str(primary.kind)
            statement = None
            if primary.old_declaration is not None:
                statement = AlterTableStatement(
                    self,
                    table,
                    DropTableConstraintAction(
                        self,
                        constraint_name=primary.name,
                        constraint=primary.old_declaration,
                    ),
                )
            drops.append(AlterStep(AlterStepRole.DROP_CONSTRAINT, statement, target=target))
            statement = None
            if primary.declaration is not None:
                statement = AlterTableStatement(
                    self, table, AddTableConstraintAction(self, primary.declaration)
                )
            additions.append(AlterStep(AlterStepRole.ADD_CONSTRAINT, statement, target=target))

        if request.partition is not None:
            partition.append(AlterStep(AlterStepRole.PARTITION_CHANGE, target="partition"))
        if request.rename:
            rename.append(
                AlterStep(
                    AlterStepRole.RENAME_TABLE,
                    AlterTableStatement(
                        self,
                        table,
                        RenameTableAction(self, table.name, request.rename),
                    ),
                    target=request.rename,
                )
            )

        steps = tuple(
            sequence_create
            + drops
            + changes
            + additions
            + column_comment_steps
            + options
            + partition
            + sequence_drop
            + rename
        )
        requires_data = any(
            column.needs_backfill or column.data_change for column in request.columns
        )
        transactional = dialect_transactional_ddl(self)
        honoured = tuple(item.value for item in request.requested)
        payload = tuple(step.statement for step in steps if step.statement is not None)
        if len(payload) != len(steps):
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.MIGRATION,),
                reason="some planned steps have no expression payload",
            )
        return AlterTableSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            steps=steps,
            statements=payload,
            ordered=True,
            failure_policy=failure_policy(transactional, len(steps) or 1),
            advisories=chain_advisories(transactional, len(steps) or 1),
            property_reports=suggestion_property_reports(honoured, honoured),
            requires_data=requires_data,
        )

    @staticmethod
    def _table_comment(comments) -> "CommentChangeShape | None":
        for comment in comments or ():
            if comment.target is CommentTarget.TABLE:
                return comment
        return None

    def _table_options_statement(self, request, table_comment):
        """One options statement from the new declaration plus the table comment."""
        new = request.table_options.new if request.table_options is not None else None
        if request.table_options is not None and not isinstance(new, MariaDBCreateTableOptions):
            return None
        kwargs = {}
        if new is not None:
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
        if table_comment is not None:
            kwargs["comment"] = "" if table_comment.clear else table_comment.new_text
        if not kwargs:
            return None
        return MariaDBAlterTableOptionsStatement(self, request.table.name, **kwargs)
