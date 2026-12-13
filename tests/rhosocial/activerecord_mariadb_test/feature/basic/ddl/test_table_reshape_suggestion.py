# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_table_reshape_suggestion.py
"""MariaDB's table-reshape answers: shadow plans, swaps, copies and refusals.

Offline only: a dialect and expression declarations, no connection.  The
assertions pin the exact MariaDB spellings and the completeness rules the
reshape value objects enforce -- every satisfied swap and copy is actionable,
every reported step carries its statement, and every refusal is an explicit
empty answer with an alternative.
"""

from rhosocial.activerecord.backend.expression.objects import Table, View
from rhosocial.activerecord.backend.expression.statements import (
    ColumnDefinition,
    CreateTableStatement,
)
from rhosocial.activerecord.backend.expression.types import CharType, IntegerType
from rhosocial.activerecord.backend.suggestion import (
    ChangePointFallback,
    DataCopyRequest,
    DataCopyRoute,
    DependentsPolicy,
    IdentityPolicy,
    ReshapeMode,
    ReshapeProperty,
    ReshapeRoute,
    ReshapeStrategy,
    SuggestionAnswerStatus,
    SuggestionValueState,
    SwapStrategy,
    TableReshapeRequest,
    TableSwapRequest,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    DataCopySuggestionSupport,
    TableReshapeSuggestionSupport,
    TableSwapSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def _dialect(version=(10, 6, 0)) -> MariaDBDialect:
    return MariaDBDialect(version)


def _create(dialect, name, *, partition=None, table_options=None):
    return CreateTableStatement(
        dialect,
        Table(dialect, name),
        [
            ColumnDefinition(dialect, "id", IntegerType(dialect)),
            ColumnDefinition(dialect, "name", CharType(dialect, 50)),
        ],
        partition=partition,
        table_options=table_options,
    )


def _assert_refused(answer, alternative):
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert not answer.is_actionable
    assert answer.reason
    assert alternative in answer.alternatives
    assert answer.native is None
    assert answer.swaps == ()
    assert answer.copies == ()
    assert answer.steps == ()
    assert answer.statements == ()


def test_mariadb_implements_the_three_reshape_protocols():
    dialect = _dialect()
    assert isinstance(dialect, TableReshapeSuggestionSupport)
    assert isinstance(dialect, TableSwapSuggestionSupport)
    assert isinstance(dialect, DataCopySuggestionSupport)


def test_shadow_reshape_carries_staging_copy_and_atomic_swap():
    dialect = _dialect()
    source = Table(dialect, "orders")
    target = Table(dialect, "orders")
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (source,),
            (target,),
            target_declarations=(_create(dialect, "orders"),),
            staging_names=("orders__staging",),
            backup_names=("orders__backup",),
            requested=(
                ReshapeProperty.ROUTE,
                ReshapeProperty.SWAP,
                ReshapeProperty.COPY,
            ),
        )
    )

    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert answer.route is ReshapeRoute.SHADOW
    assert answer.dependents_policy is DependentsPolicy.UNKNOWN
    assert answer.requires_data
    assert answer.requires_quiesce
    assert len(answer.swaps) == 1
    assert len(answer.copies) == 1
    assert all(swap.is_actionable for swap in answer.swaps)
    assert all(copy.is_actionable for copy in answer.copies)

    create_sql, _ = answer.steps[0].statement.to_sql()
    assert create_sql.startswith("CREATE TABLE `orders__staging`")
    assert "`id`" in create_sql
    assert "`name`" in create_sql

    swap_sql, _ = answer.swaps[0].statements[0].to_sql()
    assert swap_sql == (
        "RENAME TABLE `orders` TO `orders__backup`, " "`orders__staging` TO `orders`"
    )
    rollback_sql, _ = answer.swaps[0].rollback_statements[0].to_sql()
    assert rollback_sql == (
        "RENAME TABLE `orders` TO `orders__staging`, " "`orders__backup` TO `orders`"
    )

    assert answer.copies[0].route is DataCopyRoute.INSERT_SELECT
    assert answer.copies[0].chunk_key == ("id",)
    assert answer.copies[0].copy_statements == ()
    assert answer.copies[0].identity_policy is IdentityPolicy.PRESERVE
    assert all(step.statement is not None for step in answer.steps)
    assert answer.reports_cover((ReshapeProperty.ROUTE, ReshapeProperty.SWAP, ReshapeProperty.COPY))
    assert not any(
        report.name == "dependents" and report.honoured for report in answer.property_reports
    )


def test_shadow_reshape_without_a_declaration_carries_the_structure_forward():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "orders"),),
            (Table(dialect, "orders"),),
            target_declarations=(),
            staging_names=("orders__staging",),
            backup_names=("orders__backup",),
            column_mappings=((("id", "id"), ("name", "name")),),
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.route is ReshapeRoute.SHADOW
    create_sql, _ = answer.steps[0].statement.to_sql()
    assert create_sql == "CREATE TABLE `orders__staging` LIKE `orders`"
    assert answer.copies[0].chunk_key == ("id",)


def test_shadow_reshape_to_a_new_table_name_moves_old_to_backup():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "orders_old"),),
            (Table(dialect, "orders"),),
            target_declarations=(_create(dialect, "orders"),),
            staging_names=("orders__staging",),
            backup_names=("orders_old__backup",),
        )
    )
    assert answer.route is ReshapeRoute.SHADOW
    swap_sql, _ = answer.swaps[0].statements[0].to_sql()
    assert swap_sql == (
        "RENAME TABLE `orders_old` TO `orders_old__backup`, " "`orders__staging` TO `orders`"
    )


def test_table_swap_is_one_atomic_multi_pair_rename():
    dialect = _dialect()
    answer = dialect.suggest_table_swap(
        TableSwapRequest(
            staging_name="orders__staging",
            table=Table(dialect, "orders"),
            backup_name="orders__backup",
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert answer.strategy is SwapStrategy.ATOMIC_MULTI_RENAME
    assert answer.atomic
    assert answer.window == "0"
    sql, _ = answer.statements[0].to_sql()
    assert sql == ("RENAME TABLE `orders` TO `orders__backup`, " "`orders__staging` TO `orders`")
    rollback_sql, _ = answer.rollback_statements[0].to_sql()
    assert rollback_sql == (
        "RENAME TABLE `orders` TO `orders__staging`, " "`orders__backup` TO `orders`"
    )
    assert answer.is_actionable
    assert all(step.statement is not None for step in answer.steps)


def test_table_swap_refuses_a_bad_table_or_colliding_names():
    dialect = _dialect()
    bad_table = dialect.suggest_table_swap(
        TableSwapRequest(
            staging_name="orders__staging",
            table=View(dialect, "orders"),
            backup_name="orders__backup",
        )
    )
    assert bad_table.status is SuggestionAnswerStatus.REFUSED
    assert ChangePointFallback.SUPPLY_DECLARATION in bad_table.alternatives

    collision = dialect.suggest_table_swap(
        TableSwapRequest(
            staging_name="orders__staging",
            table=Table(dialect, "orders"),
            backup_name="orders__staging",
        )
    )
    assert collision.status is SuggestionAnswerStatus.REFUSED
    assert ChangePointFallback.SUPPLY_FIELD in collision.alternatives
    assert not collision.is_actionable


def test_new_name_swap_is_one_rename_without_a_backup():
    dialect = _dialect()
    answer = dialect.suggest_table_swap(
        TableSwapRequest(staging_name="orders__staging", final_name="orders")
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert answer.strategy is SwapStrategy.ATOMIC_MULTI_RENAME
    assert answer.atomic
    sql, _ = answer.statements[0].to_sql()
    assert sql == "RENAME TABLE `orders__staging` TO `orders`"
    rollback_sql, _ = answer.rollback_statements[0].to_sql()
    assert rollback_sql == "RENAME TABLE `orders` TO `orders__staging`"
    assert answer.is_actionable


def test_replace_swap_can_move_the_staging_table_to_a_new_final_name():
    dialect = _dialect()
    answer = dialect.suggest_table_swap(
        TableSwapRequest(
            staging_name="orders__staging",
            final_name="orders_v2",
            table=Table(dialect, "orders"),
            backup_name="orders__backup",
        )
    )
    sql, _ = answer.statements[0].to_sql()
    assert sql == ("RENAME TABLE `orders` TO `orders__backup`, " "`orders__staging` TO `orders_v2`")
    rollback_sql, _ = answer.rollback_statements[0].to_sql()
    assert rollback_sql == (
        "RENAME TABLE `orders_v2` TO `orders__staging`, " "`orders__backup` TO `orders`"
    )


def test_insert_select_copy_reports_chunk_key_and_batch_limit_only():
    dialect = _dialect()
    answer = dialect.suggest_data_copy(
        DataCopyRequest(
            source=Table(dialect, "orders"),
            target=Table(dialect, "orders__staging"),
            columns=(("id", "id"), ("name", "name")),
            chunk_key=("id",),
            batch_size=500,
            preserve_identity=True,
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.route is DataCopyRoute.INSERT_SELECT
    assert answer.chunk_key == ("id",)
    assert answer.batch_limit == 500
    assert answer.order_key == ("id",)
    assert answer.copy_statements == ()
    assert answer.identity_policy is IdentityPolicy.PRESERVE
    assert answer.requires_quiesce
    assert answer.is_actionable


def test_insert_select_copy_refuses_without_a_chunk_key():
    dialect = _dialect()
    answer = dialect.suggest_data_copy(
        DataCopyRequest(
            source=Table(dialect, "orders"),
            target=Table(dialect, "orders__staging"),
        )
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives
    assert not answer.is_actionable


def test_online_copy_is_refused_not_claimed():
    dialect = _dialect()
    answer = dialect.suggest_data_copy(
        DataCopyRequest(
            source=Table(dialect, "orders"),
            target=Table(dialect, "orders__staging"),
            chunk_key=("id",),
            online=True,
        )
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert ChangePointFallback.MIGRATION in answer.alternatives
    assert "online copy" in answer.reason


def test_partition_exchange_carries_the_concrete_statement():
    dialect = _dialect()
    answer = dialect.suggest_data_copy(
        DataCopyRequest(
            source=Table(dialect, "orders"),
            target=Table(dialect, "orders_2026_12"),
            target_partition="p2026_12",
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.route is DataCopyRoute.PARTITION_EXCHANGE
    assert answer.identity_policy is IdentityPolicy.PRESERVE
    assert len(answer.copy_statements) == 1
    assert answer.is_actionable
    sql, _ = answer.copy_statements[0].to_sql()
    assert sql == (
        "ALTER TABLE `orders_2026_12` EXCHANGE PARTITION `p2026_12` " "WITH TABLE `orders`"
    )


def test_partition_exchange_refuses_a_renamed_column_mapping():
    dialect = _dialect()
    answer = dialect.suggest_data_copy(
        DataCopyRequest(
            source=Table(dialect, "orders"),
            target=Table(dialect, "orders_2026_12"),
            columns=(("id", "id"), ("name", "full_name")),
            target_partition="p2026_12",
        )
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert ChangePointFallback.MIGRATION in answer.alternatives
    assert not answer.is_actionable


def test_native_reshape_is_refused_without_an_alter_chain():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "orders"),),
            (Table(dialect, "orders"),),
            target_declarations=(_create(dialect, "orders"),),
            staging_names=("orders__staging",),
            backup_names=("orders__backup",),
            strategy=ReshapeStrategy.NATIVE,
        )
    )
    _assert_refused(answer, ChangePointFallback.MIGRATION)
    assert answer.route is ReshapeRoute.NATIVE
    assert ChangePointFallback.AUTHORISED_PLAN in answer.alternatives


def test_an_enumerated_dependent_blocks_the_reshape():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "orders"),),
            (Table(dialect, "orders"),),
            target_declarations=(_create(dialect, "orders"),),
            staging_names=("orders__staging",),
            backup_names=("orders__backup",),
            dependents=("view v_orders",),
        )
    )
    _assert_refused(answer, ChangePointFallback.AUTHORISED_PLAN)
    assert answer.dependents_policy is DependentsPolicy.BLOCK
    assert "dependent" in answer.reason


def test_split_carries_two_swaps_and_two_copies():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.SPLIT,
            (Table(dialect, "orders"),),
            (Table(dialect, "orders_a"), Table(dialect, "orders_b")),
            target_declarations=(
                _create(dialect, "orders_a"),
                _create(dialect, "orders_b"),
            ),
            staging_names=("orders_a__staging", "orders_b__staging"),
            backup_names=("orders__backup",),
            column_mappings=(
                (("id", "id"), ("name", "name")),
                (("id", "id"), ("name", "name")),
            ),
            split_rules=("region = 'a'", "region = 'b'"),
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.route is ReshapeRoute.SPLIT_MERGE
    assert len(answer.swaps) == 2
    assert len(answer.copies) == 2
    assert all(swap.is_actionable for swap in answer.swaps)
    assert all(copy.is_actionable for copy in answer.copies)
    assert len(answer.statements) == 5
    assert all(step.statement is not None for step in answer.steps)

    backup_sql, _ = answer.swaps[0].statements[0].to_sql()
    first_sql, _ = answer.swaps[0].statements[1].to_sql()
    second_sql, _ = answer.swaps[1].statements[0].to_sql()
    assert backup_sql == "RENAME TABLE `orders` TO `orders__backup`"
    assert first_sql == "RENAME TABLE `orders_a__staging` TO `orders_a`"
    assert second_sql == "RENAME TABLE `orders_b__staging` TO `orders_b`"
    assert all(copy.chunk_key == ("id",) for copy in answer.copies)


def test_split_without_rules_is_refused():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.SPLIT,
            (Table(dialect, "orders"),),
            (Table(dialect, "orders_a"), Table(dialect, "orders_b")),
            target_declarations=(
                _create(dialect, "orders_a"),
                _create(dialect, "orders_b"),
            ),
            staging_names=("orders_a__staging", "orders_b__staging"),
            backup_names=("orders__backup",),
        )
    )
    _assert_refused(answer, ChangePointFallback.SUPPLY_DECLARATION)
    assert answer.route is ReshapeRoute.SPLIT_MERGE


def test_merge_carries_one_swap_and_a_copy_per_source():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.MERGE,
            (Table(dialect, "orders_2026"), Table(dialect, "orders_2027")),
            (Table(dialect, "orders"),),
            target_declarations=(_create(dialect, "orders"),),
            staging_names=("orders__staging",),
            backup_names=("orders_2026__backup", "orders_2027__backup"),
            column_mappings=((("id", "id"), ("name", "name")),),
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.route is ReshapeRoute.SPLIT_MERGE
    assert len(answer.swaps) == 1
    assert len(answer.copies) == 2
    assert len(answer.statements) == 4
    assert all(copy.chunk_key == ("id",) for copy in answer.copies)
    backup_sql = [statement.to_sql()[0] for statement in answer.swaps[0].statements[:-1]]
    assert backup_sql == [
        "RENAME TABLE `orders_2026` TO `orders_2026__backup`",
        "RENAME TABLE `orders_2027` TO `orders_2027__backup`",
    ]
    sql, _ = answer.swaps[0].statements[-1].to_sql()
    assert sql == "RENAME TABLE `orders__staging` TO `orders`"


def test_merge_without_a_target_declaration_is_refused():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.MERGE,
            (Table(dialect, "orders_2026"), Table(dialect, "orders_2027")),
            (Table(dialect, "orders"),),
            staging_names=("orders__staging",),
        )
    )
    _assert_refused(answer, ChangePointFallback.SUPPLY_DECLARATION)


def test_unrenderable_target_declaration_is_refused():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "orders"),),
            (Table(dialect, "orders"),),
            target_declarations=(object(),),
            staging_names=("orders__staging",),
            backup_names=("orders__backup",),
        )
    )
    _assert_refused(answer, ChangePointFallback.SUPPLY_DECLARATION)


def test_online_reshape_is_refused():
    dialect = _dialect()
    answer = dialect.suggest_table_reshape(
        TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "orders"),),
            (Table(dialect, "orders"),),
            target_declarations=(_create(dialect, "orders"),),
            staging_names=("orders__staging",),
            backup_names=("orders__backup",),
            online=True,
        )
    )
    _assert_refused(answer, ChangePointFallback.MIGRATION)
    assert "online" in answer.reason


def test_no_answer_uses_the_absorbed_state():
    dialect = _dialect()
    answers = [
        dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "orders"),),
                (Table(dialect, "orders"),),
                target_declarations=(_create(dialect, "orders"),),
                staging_names=("orders__staging",),
                backup_names=("orders__backup",),
            )
        ),
        dialect.suggest_table_swap(
            TableSwapRequest(
                staging_name="orders__staging",
                table=Table(dialect, "orders"),
                backup_name="orders__backup",
            )
        ),
        dialect.suggest_data_copy(
            DataCopyRequest(
                source=Table(dialect, "orders"),
                target=Table(dialect, "orders__staging"),
                chunk_key=("id",),
            )
        ),
    ]
    assert all(answer.state is not SuggestionValueState.ABSORBED for answer in answers)
