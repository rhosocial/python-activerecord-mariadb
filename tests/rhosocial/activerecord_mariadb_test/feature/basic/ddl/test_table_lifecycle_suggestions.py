# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_table_lifecycle_suggestions.py
"""MariaDB's CREATE/DROP TABLE plans: inline declarations, sequence steps.

MariaDB inlines indexes, comments, foreign keys and the partition clause in
CREATE TABLE, and its DDL autocommits. A sequence-backed key is a pre-step, and
an explicitly dropped sequence follows the table -- both only where the
version's own probes allow the statement. Offline only.
"""

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    CommentShape,
    ConstraintKind,
    ConstraintShape,
    CreateTableRequest,
    DropTableRequest,
    FailurePolicy,
    GeneratedKeyPreference,
    GeneratedKeyRequest,
    IndexShape,
    PartitionProperty,
    PartitionRequest,
    PartitionStrategy,
    SequenceDisposition,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableAdvisory,
    TableStepRole,
)

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def _dialect(version=(10, 3, 0)) -> MariaDBDialect:
    return MariaDBDialect(version=version)


def _table(dialect) -> Table:
    return Table(dialect, "orders")


def _sequence_key(dialect) -> GeneratedKeyRequest:
    return GeneratedKeyRequest(
        default_type=IntegerType(dialect),
        preference=GeneratedKeyPreference.SEQUENCE,
        owner="orders.id",
    )


class TestCreatePlan:
    def test_plain_request_keeps_the_historical_answer(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(CreateTableRequest(table=_table(dialect)))

        assert answer.status is SuggestionAnswerStatus.SATISFIED
        assert answer.state is SuggestionValueState.ABSORBED
        assert answer.inline is True
        assert answer.statements == ()
        assert answer.steps == ()
        assert answer.transactional_ddl is False

    def test_auto_increment_key_stays_inline(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect),
                generated_key=GeneratedKeyRequest(
                    default_type=IntegerType(dialect), owner="orders.id"
                ),
            )
        )

        assert answer.generated_key.mechanism.value == "auto_increment"
        assert answer.step_roles == (TableStepRole.TABLE,)
        assert answer.inline is True

    def test_sequence_key_is_a_pre_step_and_warns(self):
        dialect = _dialect((10, 3, 0))
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect), generated_key=_sequence_key(dialect)
            )
        )

        assert answer.step_roles == (
            TableStepRole.GENERATED_KEY_OBJECT,
            TableStepRole.TABLE,
        )
        assert answer.steps[0].statement is None
        assert answer.inline is False
        assert answer.failure_policy is FailurePolicy.STOP_AND_REPORT
        assert TableAdvisory.NON_TRANSACTIONAL_CHAIN in answer.advisories

    def test_sequence_key_is_refused_before_10_3(self):
        dialect = _dialect((10, 2, 0))
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect), generated_key=_sequence_key(dialect)
            )
        )

        assert answer.generated_key.mechanism.value == "none"
        assert answer.step_roles == (TableStepRole.TABLE,)
        assert answer.inline is True

    def test_inline_layout_keeps_index_and_comment_with_the_table(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect),
                indexes=(IndexShape(name="ix_orders_no", columns=("number",)),),
                comments=CommentShape(table=True, columns=("number",)),
            )
        )

        assert answer.layout.strategy == "single"
        assert answer.step_roles == (TableStepRole.TABLE,)
        assert answer.inline is True

    def test_foreign_key_and_partition_stay_in_the_table_statement(self):
        dialect = _dialect()
        partition = PartitionRequest.for_build(
            PartitionStrategy.RANGE,
            keys=("id",),
            requested=(PartitionProperty.TABLE,),
        )
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect),
                constraints=(
                    ConstraintShape(
                        kind=ConstraintKind.FOREIGN_KEY, name="fk_orders_user"
                    ),
                ),
                partition=partition,
            )
        )

        assert answer.partition is partition
        assert answer.step_roles == (TableStepRole.TABLE,)
        assert TableStepRole.CONSTRAINT not in answer.step_roles
        assert TableStepRole.PARTITION_CHILD not in answer.step_roles


class TestDropPlan:
    def test_plain_request_keeps_the_historical_answer(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(DropTableRequest(table=_table(dialect)))

        assert answer.status is SuggestionAnswerStatus.SATISFIED
        assert answer.state is SuggestionValueState.VALUED
        assert answer.inline is True
        assert answer.steps == ()
        assert answer.statements[0].to_sql()[0] == "DROP TABLE `orders`"

    def test_dependent_constraint_precedes_the_table_and_warns(self):
        dialect = _dialect((10, 3, 0))
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect),
                inbound_foreign_keys=("order_items.order_id",),
            )
        )

        assert answer.step_roles == (
            TableStepRole.DEPENDENT_CONSTRAINT,
            TableStepRole.TABLE,
        )
        sql, params = answer.steps[0].statement.to_sql()
        assert " ".join(sql.split()) == (
            "ALTER TABLE `order_items` DROP CONSTRAINT `order_id`"
        )
        assert params == ()
        assert answer.inline is False
        assert answer.failure_policy is FailurePolicy.STOP_AND_REPORT
        assert TableAdvisory.NO_SUCCESS_GUARANTEE in answer.advisories
        assert len(answer.statements) == 2

    def test_dependent_constraint_is_named_without_sql_before_10_2_1(self):
        dialect = _dialect((10, 1, 0))
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect),
                inbound_foreign_keys=("order_items.order_id",),
            )
        )

        assert answer.step_roles == (
            TableStepRole.DEPENDENT_CONSTRAINT,
            TableStepRole.TABLE,
        )
        assert answer.steps[0].target == "order_items.order_id"
        assert answer.steps[0].statement is None
        assert [type(item).__name__ for item in answer.statements] == [
            "DropTableStatement"
        ]

    def test_external_sequence_follows_the_table(self):
        dialect = _dialect((10, 3, 0))
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect), external_sequences=("orders_audit_seq",)
            )
        )

        assert answer.step_roles == (TableStepRole.TABLE, TableStepRole.SEQUENCE)
        assert answer.steps[-1].target == "orders_audit_seq"
        assert answer.steps[-1].statement.to_sql()[0] == (
            "DROP SEQUENCE `orders_audit_seq`"
        )
        assert answer.sequence_dispositions == (
            ("orders_audit_seq", SequenceDisposition.EXTERNAL_OWNER),
        )

    def test_external_sequence_has_no_sql_before_10_3(self):
        dialect = _dialect((10, 2, 0))
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect), external_sequences=("orders_audit_seq",)
            )
        )

        assert answer.step_roles == (TableStepRole.TABLE, TableStepRole.SEQUENCE)
        assert answer.steps[-1].statement is None
        assert answer.sequence_dispositions == (
            ("orders_audit_seq", SequenceDisposition.EXTERNAL_OWNER),
        )

    def test_owned_sequence_is_reported_not_dropped(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(
            DropTableRequest(table=_table(dialect), owned_sequences=("orders_id_seq",))
        )

        assert answer.steps == ()
        assert answer.sequence_dispositions == (
            ("orders_id_seq", SequenceDisposition.KEPT),
        )

    def test_drop_modifiers_reach_the_statement(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(
            DropTableRequest(table=_table(dialect), if_exists=True, restrict=True)
        )

        assert answer.statements[0].to_sql()[0] == "DROP TABLE IF EXISTS `orders` RESTRICT"
