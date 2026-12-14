# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_alter_table_suggestion.py
"""MariaDB's per-operation ALTER TABLE suggestions: native and refused answers.

Offline only: a dialect and expression references, no connection.  Every
operation is its own decision point, so each test asks one request class.
"""

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    ColumnDefinition,
    IndexDefinition,
)
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression.statements.table_options import (
    MariaDBCreateTableOptions,
)
from rhosocial.activerecord.backend.suggestion import (
    AlterAddColumnRequest,
    AlterAddIndexRequest,
    AlterCommentRequest,
    AlterCreateSequenceRequest,
    AlterDropColumnRequest,
    AlterDropSequenceRequest,
    AlterModifyColumnRequest,
    AlterStepRole,
    AlterTableOperation,
    AlterTableOptionsRequest,
    CommentTarget,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableObjectOperation,
    definitions,
    protocols,
)


def _dialect(version=(10, 6, 0)) -> MariaDBDialect:
    return MariaDBDialect(version)


def _table(dialect=None):
    dialect = dialect or _dialect()
    return Table(dialect, "demo")


def _column(dialect, name="code"):
    return ColumnDefinition(dialect, name, IntegerType(dialect))


def _protocols(operation):
    stem = "Alter" + "".join(part.capitalize() for part in operation.value.split("_"))
    return (
        vars(definitions)[stem + "Request"],
        vars(protocols)[stem + "SuggestionSupport"],
    )


def test_every_operation_has_its_own_protocol():
    dialect = _dialect()
    for operation in AlterTableOperation:
        _, protocol = _protocols(operation)
        assert isinstance(dialect, protocol), protocol.__name__


def test_add_column_is_a_native_step():
    dialect = _dialect()
    answer = dialect.suggest_alter_add_column(
        AlterAddColumnRequest(table=_table(dialect), declaration=_column(dialect))
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert answer.step_roles == (AlterStepRole.ADD_COLUMN,)


def test_drop_column_is_a_native_step():
    dialect = _dialect()
    answer = dialect.suggest_alter_drop_column(
        AlterDropColumnRequest(table=_table(dialect), name="legacy")
    )
    assert answer.state is SuggestionValueState.VALUED
    assert answer.step_roles == (AlterStepRole.DROP_COLUMN,)


def test_add_index_is_a_native_step():
    dialect = _dialect()
    answer = dialect.suggest_alter_add_index(
        AlterAddIndexRequest(
            table=_table(dialect),
            declaration=IndexDefinition(dialect, name="idx_code", columns=["code"]),
        )
    )
    assert answer.state is SuggestionValueState.VALUED
    assert answer.step_roles == (AlterStepRole.ADD_INDEX,)


def test_create_and_drop_sequence_are_native_steps():
    dialect = _dialect()
    create = dialect.suggest_alter_create_sequence(
        AlterCreateSequenceRequest(table=_table(dialect), name="demo_seq")
    )
    assert create.step_roles == (AlterStepRole.SEQUENCE_CREATE,)

    drop = dialect.suggest_alter_drop_sequence(
        AlterDropSequenceRequest(table=_table(dialect), name="demo_seq")
    )
    assert drop.step_roles == (AlterStepRole.SEQUENCE_DROP,)


def test_a_table_comment_is_one_alter_table_options_step():
    dialect = _dialect()
    answer = dialect.suggest_alter_comment(
        AlterCommentRequest(
            table=_table(dialect),
            target=CommentTarget.TABLE,
            change=TableObjectOperation.ALTER,
            new_text="demo",
        )
    )
    assert answer.step_roles == (AlterStepRole.TABLE_OPTIONS,)
    sql, _ = answer.steps[0].statement.to_sql()
    assert sql.startswith("ALTER TABLE")
    assert "COMMENT" in sql


def test_new_table_options_are_rendered_from_the_typed_declaration():
    dialect = _dialect()
    options = MariaDBCreateTableOptions(dialect, engine="InnoDB", charset="utf8mb4")
    answer = dialect.suggest_alter_table_options(
        AlterTableOptionsRequest(table=_table(dialect), new=options)
    )
    assert answer.step_roles == (AlterStepRole.TABLE_OPTIONS,)
    sql, _ = answer.steps[0].statement.to_sql()
    assert "ENGINE=InnoDB" in sql
    assert "CHARSET=utf8mb4" in sql


def test_table_options_without_its_typed_declaration_are_refused():
    answer = _dialect().suggest_alter_table_options(
        AlterTableOptionsRequest(table=_table())
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert answer.fallbacks


def test_a_backfill_marks_the_plan_incomplete():
    dialect = _dialect()
    answer = dialect.suggest_alter_modify_column(
        AlterModifyColumnRequest(
            table=_table(dialect),
            name="code",
            old_declaration=_column(dialect),
            new_declaration=_column(dialect),
            needs_backfill=True,
        )
    )
    assert answer.state is SuggestionValueState.VALUED
    assert answer.requires_data
    assert not answer.is_complete
