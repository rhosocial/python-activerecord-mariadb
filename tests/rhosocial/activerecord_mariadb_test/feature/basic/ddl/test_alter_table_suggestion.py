# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_alter_table_suggestion.py
"""MariaDB's ALTER TABLE plan: in-place actions, sequences and routes.

Offline only: a dialect and expression references, no connection.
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
    AlterStepRole,
    AlterTableProperty,
    AlterTableRequest,
    ChangePointFallback,
    ColumnChangeShape,
    CommentChangeShape,
    CommentTarget,
    FailurePolicy,
    IndexChangeShape,
    SequenceChangeShape,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableAdvisory,
    TableObjectOperation,
    TableOptionsChangeShape,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    AlterTableSuggestionSupport,
)


def _dialect(version=(10, 6, 0)) -> MariaDBDialect:
    return MariaDBDialect(version)


def _table(dialect=None):
    dialect = dialect or _dialect()
    return Table(dialect, "demo")


def test_mariadb_implements_the_alter_protocol():
    assert isinstance(_dialect(), AlterTableSuggestionSupport)


def test_in_place_plan_orders_drop_before_add_and_keeps_index_after_column():
    dialect = _dialect()
    request = AlterTableRequest(
        table=_table(dialect),
        columns=(
            ColumnChangeShape("legacy", TableObjectOperation.DROP),
            ColumnChangeShape(
                "code",
                TableObjectOperation.CREATE,
                new_declaration=ColumnDefinition(
                    dialect, "code", IntegerType(dialect)
                ),
            ),
        ),
        indexes=(
            IndexChangeShape(
                "idx_code",
                TableObjectOperation.CREATE,
                declaration=IndexDefinition(
                    dialect, name="idx_code", columns=["code"]
                ),
            ),
        ),
    )
    answer = dialect.suggest_alter_table(request)
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert len(answer.statements) == 3
    assert answer.step_roles == (
        AlterStepRole.DROP_COLUMN,
        AlterStepRole.ADD_COLUMN,
        AlterStepRole.ADD_INDEX,
    )
    assert answer.failure_policy is FailurePolicy.STOP_AND_REPORT
    assert TableAdvisory.NON_TRANSACTIONAL_CHAIN in answer.advisories


def test_a_sequence_create_precedes_the_column_and_a_drop_follows_it():
    dialect = _dialect()
    request = AlterTableRequest(
        table=_table(dialect),
        columns=(
            ColumnChangeShape(
                "code",
                TableObjectOperation.CREATE,
                new_declaration=ColumnDefinition(
                    dialect, "code", IntegerType(dialect)
                ),
            ),
        ),
        sequences=(SequenceChangeShape(TableObjectOperation.CREATE, name="demo_seq"),),
    )
    answer = dialect.suggest_alter_table(request)
    assert answer.step_roles == (
        AlterStepRole.SEQUENCE_CREATE,
        AlterStepRole.ADD_COLUMN,
    )

    drop_request = AlterTableRequest(
        table=_table(dialect),
        sequences=(SequenceChangeShape(TableObjectOperation.DROP, name="demo_seq"),),
    )
    drop_answer = dialect.suggest_alter_table(drop_request)
    assert drop_answer.step_roles == (AlterStepRole.SEQUENCE_DROP,)


def test_a_table_comment_is_one_alter_table_options_step():
    dialect = _dialect()
    request = AlterTableRequest(
        table=_table(dialect),
        comments=(
            CommentChangeShape(
                CommentTarget.TABLE,
                TableObjectOperation.ALTER,
                new_text="demo",
            ),
        ),
    )
    answer = dialect.suggest_alter_table(request)
    assert answer.step_roles == (AlterStepRole.TABLE_OPTIONS,)
    sql, _ = answer.steps[0].statement.to_sql()
    assert sql.startswith("ALTER TABLE")
    assert "COMMENT" in sql


def test_new_table_options_are_rendered_from_the_typed_declaration():
    dialect = _dialect()
    options = MariaDBCreateTableOptions(dialect, engine="InnoDB", charset="utf8mb4")
    request = AlterTableRequest(
        table=_table(dialect),
        table_options=TableOptionsChangeShape(new=options, changed=("engine",)),
    )
    answer = dialect.suggest_alter_table(request)
    assert answer.step_roles == (AlterStepRole.TABLE_OPTIONS,)
    sql, _ = answer.steps[0].statement.to_sql()
    assert "ENGINE=InnoDB" in sql
    assert "CHARSET=utf8mb4" in sql


def test_table_options_without_its_typed_declaration_are_refused():
    request = AlterTableRequest(
        table=_table(),
        table_options=TableOptionsChangeShape(changed=("engine",)),
    )
    answer = _dialect().suggest_alter_table(request)
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives


def test_a_backfill_marks_the_plan_incomplete():
    request = AlterTableRequest(
        table=_table(),
        columns=(
            ColumnChangeShape(
                "code",
                TableObjectOperation.CREATE,
                new_declaration=ColumnDefinition(
                    _dialect(), "code", IntegerType(_dialect())
                ),
                needs_backfill=True,
            ),
        ),
        requested=(AlterTableProperty.COLUMNS,),
    )
    answer = _dialect().suggest_alter_table(request)
    assert answer.requires_data
    assert answer.data is None
    assert not answer.is_complete
