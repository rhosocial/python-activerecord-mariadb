# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/alter_comment_suggestion.py
"""MariaDB's COMMENT ALTER suggestion.

A table comment is a table option, so it rides MariaDB's ``ALTER TABLE ...
COMMENT = ...`` options statement.  A column comment is not a standalone
statement on MariaDB: the column has to be restated with ``MODIFY COLUMN``,
and this request carries no column declaration, so that target is refused and
points at a migration.
"""

from __future__ import annotations

from ....suggestion import (
    AlterCommentRequest,
    AlterCommentSuggestion,
    AlterStep,
    AlterStepRole,
    AlterTableProperty,
    ChangePointFallback,
    CommentTarget,
    TableObjectOperation,
)
from ..expression.statements.alter_table_options import MariaDBAlterTableOptionsStatement
from ._alter_common import _MariaDBAlterSuggestionBase

__all__ = ["MariaDBAlterCommentSuggestionMixin"]


class MariaDBAlterCommentSuggestionMixin(_MariaDBAlterSuggestionBase):
    """Answer the COMMENT ALTER operation for MariaDB."""

    def suggest_alter_comment(self, request: AlterCommentRequest) -> AlterCommentSuggestion:
        """Set or clear the table comment; refuse a column comment."""
        table = self._table(request)
        if table is None:
            return self._no_table(AlterCommentSuggestion, request)
        if request.target is CommentTarget.COLUMN:
            return self._refused(
                AlterCommentSuggestion,
                request,
                fallbacks=(ChangePointFallback.MIGRATION,),
                reason=(
                    "MariaDB has no standalone column-comment statement; "
                    "restate the column with MODIFY COLUMN in a migration"
                ),
                reasons={
                    AlterTableProperty.COMMENTS: "a column comment needs the column declaration"
                },
            )
        if request.clear or request.change is TableObjectOperation.DROP:
            text = ""
        elif request.new_text is not None:
            text = request.new_text
        else:
            return self._refused(
                AlterCommentSuggestion,
                request,
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="COMMENT needs the new text or an explicit clear",
                reasons={AlterTableProperty.COMMENTS: "no comment text was supplied"},
            )
        statement = MariaDBAlterTableOptionsStatement(self, table.name, comment=text)
        return self._valued(
            AlterCommentSuggestion,
            request,
            (AlterStep(AlterStepRole.TABLE_OPTIONS, statement, target=table.name),),
            honoured=(
                AlterTableProperty.COMMENTS,
                AlterTableProperty.TRANSACTIONAL,
            ),
        )
