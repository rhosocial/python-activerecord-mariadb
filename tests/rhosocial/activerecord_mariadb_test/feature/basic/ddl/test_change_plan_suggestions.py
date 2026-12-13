# tests/rhosocial/activerecord_mariadb_test/feature/basic/ddl/test_change_plan_suggestions.py
"""Contract tests for MariaDB's four change-plan suggestion protocols.

Each point is answered with a tri-state value: a tuple of real expression
nodes, or ``False`` when the MariaDB grammar / existing node set cannot express
the change, or ``None`` when nothing needs doing. Tests here pin the exact
rendered SQL of every supported chain and record the evidence behind each
refusal.
"""

import inspect
import re
from enum import Enum

from rhosocial.activerecord.backend.expression import BaseExpression, Column, Parameter
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.predicates import ComparisonPredicate
from rhosocial.activerecord.backend.expression.statements import (
    AddIndexAction,
    AddTableConstraintAction,
    ColumnDefinition,
    DropIndexAction,
    DropTableConstraintAction,
    IndexDefinition,
    TableCheckConstraint,
    TableConstraint,
    TableExcludeConstraint,
    TableForeignKeyConstraint,
    TablePrimaryKeyConstraint,
    TableUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.statements.ddl_alter import ModifyColumnAction
from rhosocial.activerecord.backend.expression.statements.ddl_partition import PartitionClause
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    ChangePointFallback,
    ColumnReorderSuggestion,
    PartitionRetentionRequest,
    PartitionSchemeChangeSuggestion,
    PartitionStrategy,
    TableConstraintChangeSuggestion,
    TableIndexChangeSuggestion,
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    ColumnReorderSuggestionSupport,
    PartitionSchemeChangeSuggestionSupport,
    TableConstraintChangeSuggestionSupport,
    TableIndexChangeSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression.operators.partition import (
    MariaDBCoalescePartitionExpression,
    MariaDBDropPartitionExpression,
    MariaDBRemovePartitioningExpression,
)
from rhosocial.activerecord.backend.impl.mariadb.expression.query_parts.partition import (
    MariaDBPartitionValue,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.column_reorder_suggestion import (
    NO_MODIFY_COLUMN_REASON as REORDER_NO_MODIFY_COLUMN_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.column_reorder_suggestion import (
    NO_TABLE_REASON as REORDER_NO_TABLE_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.column_reorder_suggestion import (
    UNSUPPORTED_REASON as REORDER_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.partition_scheme_change_suggestion import (
    ADD_SCHEME_UNSUPPORTED_REASON,
    NON_DESTRUCTIVE_EVIDENCE,
    PARTITION_REMOVAL_UNSUPPORTED_REASON,
    REBUILD_UNSUPPORTED_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.table_constraint_change_suggestion import (
    AMBIGUOUS_BRANCH_REASON,
    NO_ADD_CONSTRAINT_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.table_constraint_change_suggestion import (
    NO_TABLE_REASON as CONSTRAINT_NO_TABLE_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.table_constraint_change_suggestion import (
    UNSUPPORTED_CONSTRAINT_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.table_index_change_suggestion import (
    NO_INDEX_ACTIONS_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.table_index_change_suggestion import (
    NO_TABLE_REASON as INDEX_NO_TABLE_REASON,
)
from rhosocial.activerecord.backend.impl.mariadb.suggestion.table_index_change_suggestion import (
    UNSUPPORTED_INDEX_REASON,
)


def _freeze(value):
    """Comparable form of a declaration value, without rendering SQL."""
    if value is None or isinstance(value, (str, int, float, bool, bytes, tuple)):
        return value
    if isinstance(value, Enum):
        return ("enum", type(value).__name__, value.name)
    if isinstance(value, BaseExpression):
        return ("params", _freeze(value.get_params()))
    if isinstance(value, (list, set, frozenset)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, dict):
        return tuple(sorted((str(key), _freeze(item)) for key, item in value.items()))
    return ("repr", repr(value))


def _dialect(version=(13, 1, 1)):
    return MariaDBDialect(version=version)


def _sql(operations):
    return [operation.to_sql()[0] for operation in operations]


def _projection(dialect, fields):
    """The shape core's ``_freeze`` gives a change point's declaration."""
    return ("params", tuple(sorted((key, _freeze(value)) for key, value in fields.items())))


def _unique(dialect, name, column):
    return TableConstraint(dialect, branch=TableUniqueConstraint(dialect, [column]), name=name)


def _columns(dialect, names):
    """Full, typed column definitions keyed by database column name."""
    return {name: ColumnDefinition(dialect, name, IntegerType(dialect)) for name in names}


def _reorder(dialect, old_order, new_order, fields):
    return dialect.suggest_column_reorder(
        ColumnReorderSuggestion(
            table_name="events",
            old_order=old_order,
            new_order=new_order,
            reordered_columns=tuple(n for n in new_order if n in old_order),
            new_fields=fields,
        )
    )


# --- registration and the tri-state value ---------------------------------


def test_dialect_satisfies_four_change_plan_protocols():
    dialect = _dialect()
    for protocol in (
        ColumnReorderSuggestionSupport,
        TableConstraintChangeSuggestionSupport,
        TableIndexChangeSuggestionSupport,
        PartitionSchemeChangeSuggestionSupport,
    ):
        assert isinstance(dialect, protocol)


def test_all_four_answers_keep_the_frozen_tri_state():
    for cls in (
        ColumnReorderSuggestion,
        TableConstraintChangeSuggestion,
        TableIndexChangeSuggestion,
        PartitionSchemeChangeSuggestion,
    ):
        point = cls(operations=False)
        assert point.state == "unaddressable"
        assert cls(operations=None).state == "absent"
        assert cls(operations=()).state == "actions"
        try:
            point.operations = None
        except Exception as error:
            assert type(error).__name__ == "FrozenInstanceError"
        else:
            raise AssertionError(f"{cls.__name__} must be frozen")


# --- column reorder ---------------------------------------------------------


def test_column_reorder_is_explicitly_unaddressable():
    dialect = _dialect()
    point = ColumnReorderSuggestion(
        table_name="events",
        old_order=("id", "created_at"),
        new_order=("created_at", "id"),
        reordered_columns=("id", "created_at"),
    )
    answer = dialect.suggest_column_reorder(point)
    assert answer.operations is False
    assert answer.state == "unaddressable"
    # A refusal names the mechanism kind, and the prose survives in the reason.
    assert answer.alternatives == (
        ChangePointFallback.SUPPLY_DECLARATION,
        ChangePointFallback.REBUILD,
    )
    assert answer.reason == REORDER_REASON


def test_column_reorder_refusal_evidence_is_the_missing_column_definition():
    # The point carries names only.
    point = ColumnReorderSuggestion(reordered_columns=("id", "created_at"))
    assert all(isinstance(name, str) for name in point.reordered_columns)
    # The one reorder-capable node needs a full definition, including a type.
    assert inspect.signature(ModifyColumnAction.__init__).parameters["column"].default is (
        inspect.Parameter.empty
    )
    assert inspect.signature(ColumnDefinition.__init__).parameters["data_type"].default is (
        inspect.Parameter.empty
    )
    assert "MODIFY COLUMN" in REORDER_REASON
    assert "ColumnDefinition" in REORDER_REASON
    assert "Drop + add" in REORDER_REASON


def test_column_reorder_with_full_definitions_reorders_in_place():
    dialect = _dialect()
    answer = _reorder(
        dialect,
        ("id", "created_at"),
        ("created_at", "id"),
        _columns(dialect, ("id", "created_at")),
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0].action, ModifyColumnAction)
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` MODIFY COLUMN `id` INT AFTER `created_at`"
    ]
    # In-place repositioning only: no DROP TABLE, no DROP + ADD pair.
    assert all(isinstance(op.action, ModifyColumnAction) for op in answer.operations)


def test_column_reorder_uses_first_for_the_new_first_column():
    dialect = _dialect()
    answer = _reorder(
        dialect,
        ("id", "created_at", "ts"),
        ("ts", "id", "created_at"),
        _columns(dialect, ("id", "created_at", "ts")),
    )
    assert answer.state == "actions"
    action = answer.operations[0].action
    assert action.first is True and action.after_column is None
    assert _sql(answer.operations) == ["ALTER TABLE `events` MODIFY COLUMN `ts` INT FIRST"]


def test_column_reorder_emits_one_statement_per_moved_column():
    dialect = _dialect()
    answer = _reorder(
        dialect,
        ("a", "b", "c", "d", "e"),
        ("c", "d", "a", "b", "e"),
        _columns(dialect, ("a", "b", "c", "d", "e")),
    )
    assert answer.state == "actions"
    assert len(answer.operations) == 2
    assert [op.action.column.name for op in answer.operations] == ["a", "b"]
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` MODIFY COLUMN `a` INT AFTER `d`",
        "ALTER TABLE `events` MODIFY COLUMN `b` INT AFTER `a`",
    ]


def test_column_reorder_reuses_the_points_own_definition_objects():
    dialect = _dialect()
    fields = _columns(dialect, ("id", "created_at"))
    point = ColumnReorderSuggestion(
        table_name="events",
        old_order=("id", "created_at"),
        new_order=("created_at", "id"),
        reordered_columns=("id", "created_at"),
        new_fields=fields,
    )
    answer = dialect.suggest_column_reorder(point)
    assert answer.operations[0].action.column is fields["id"]
    assert answer.operations[0].action.column.data_type is not None


def test_column_reorder_without_a_definition_for_a_moved_column_is_refused():
    dialect = _dialect()
    # Full definitions exist, but not for the column that actually moves.
    fields = _columns(dialect, ("created_at",))
    answer = _reorder(dialect, ("id", "created_at"), ("created_at", "id"), fields)
    assert answer.operations is False
    assert answer.state == "unaddressable"
    assert answer.alternatives == (
        ChangePointFallback.SUPPLY_DECLARATION,
        ChangePointFallback.REBUILD,
    )
    # The prose that named both concrete paths stays in the reason.
    assert "Carry a complete ColumnDefinition" in answer.reason
    assert "rebuild the table with the target column order" in answer.reason


def test_column_reorder_with_no_position_change_is_absent():
    dialect = _dialect()
    answer = _reorder(
        dialect, ("id", "created_at"), ("id", "created_at"), _columns(dialect, ("id", "created_at"))
    )
    assert answer.operations is None
    assert answer.state == "absent"


# --- table constraint change ------------------------------------------------


def test_constraint_change_renders_drop_then_add():
    dialect = _dialect()
    old = _unique(dialect, "uq_old", "id")
    new = _unique(dialect, "uq_new", "created_at")
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(
            table_name="events", old_constraints=(old,), new_constraints=(new,)
        )
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0].action, DropTableConstraintAction)
    assert isinstance(answer.operations[1].action, AddTableConstraintAction)
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` DROP CONSTRAINT `uq_old`",
        "ALTER TABLE `events` ADD CONSTRAINT `uq_new` UNIQUE (`created_at`)",
    ]


def test_constraint_add_from_frozen_projection_with_explicit_kind():
    dialect = _dialect()
    projection = _projection(
        dialect,
        {
            "kind": "UNIQUE",
            "name": "uq_frozen",
            "branch": _projection(dialect, {"kind": "UNIQUE", "columns": ("created_at",)}),
        },
    )
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(table_name="events", new_constraints=(projection,))
    )
    assert answer.state == "actions"
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` ADD CONSTRAINT `uq_frozen` UNIQUE (`created_at`)"
    ]


def test_constraint_drop_below_the_drop_constraint_floor_uses_drop_index():
    old_dialect = _dialect((10, 1, 4))
    assert old_dialect.supports_drop_constraint() is False
    constraint = _unique(old_dialect, "uq_old", "id")
    answer = old_dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(table_name="events", old_constraints=(constraint,))
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0].action, DropIndexAction)
    assert _sql(answer.operations) == ["ALTER TABLE `events` DROP INDEX `uq_old`"]


def test_primary_key_drop_uses_drop_primary_key_on_every_version():
    for version in ((10, 1, 4), (13, 1, 1)):
        dialect = _dialect(version)
        constraint = TableConstraint(
            dialect, branch=TablePrimaryKeyConstraint(dialect, ["id"]), name="pk_x"
        )
        answer = dialect.suggest_table_constraint_change(
            TableConstraintChangeSuggestion(table_name="events", old_constraints=(constraint,))
        )
        assert answer.state == "actions"
        assert _sql(answer.operations) == ["ALTER TABLE `events` DROP PRIMARY KEY"]


def test_ambiguous_frozen_constraint_add_is_refused():
    dialect = _dialect()
    frozen = _freeze(_unique(dialect, "uq_created", "created_at"))
    # Core's projection drops the branch class: columns alone cannot say
    # whether this is PRIMARY KEY or UNIQUE.
    assert "kind" not in frozen[1][0][1][1][0]
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(table_name="events", new_constraints=(frozen,))
    )
    assert answer.operations is False
    assert "PRIMARY KEY" in AMBIGUOUS_BRANCH_REASON
    assert "UNIQUE" in AMBIGUOUS_BRANCH_REASON


def test_constraint_kinds_mariDB_has_no_add_node_for_are_refused():
    dialect = _dialect()
    exclude = TableConstraint(
        dialect,
        branch=TableExcludeConstraint(dialect, ["id"]),
        name="ex_id",
    )
    refused = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(table_name="events", new_constraints=(exclude,))
    )
    assert refused.operations is False
    assert refused.alternatives == (
        ChangePointFallback.MIGRATION,
        ChangePointFallback.REBUILD,
    )
    assert "declare the constraint explicitly in a migration" in refused.reason
    assert "rebuild the table with the target constraints" in refused.reason

    frozen_check = _projection(
        dialect,
        {
            "name": "ck_id",
            "branch": _projection(dialect, {"condition": _freeze("id > 0")}),
        },
    )
    refused = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(table_name="events", new_constraints=(frozen_check,))
    )
    assert refused.operations is False
    assert refused.alternatives == (
        ChangePointFallback.MIGRATION,
        ChangePointFallback.REBUILD,
    )
    assert "declare the constraint explicitly in a migration" in refused.reason


def test_constraint_traits_mariDB_cannot_spell_are_refused():
    dialect = _dialect()
    deferrable = TableConstraint(
        dialect, branch=TableUniqueConstraint(dialect, ["id"]), name="uq_id", deferrable=True
    )
    assert dialect.supports_deferrable_constraint() is False
    refused = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(table_name="events", new_constraints=(deferrable,))
    )
    assert refused.operations is False
    assert refused.alternatives == (
        ChangePointFallback.MIGRATION,
        ChangePointFallback.REBUILD,
    )
    assert refused.reason == UNSUPPORTED_CONSTRAINT_REASON


def test_no_constraint_change_returns_none():
    dialect = _dialect()
    constraint = _unique(dialect, "uq_id", "id")
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(
            table_name="events",
            old_constraints=(constraint,),
            new_constraints=(_freeze(constraint),),
        )
    )
    assert answer.operations is None
    assert answer.state == "absent"


def test_constraint_add_uses_live_declaration_over_ambiguous_frozen_projection():
    dialect = _dialect()
    declaration = _unique(dialect, "uq_created", "created_at")
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(
            table_name="events",
            # The frozen projection is columns-only and ambiguous; the live
            # declaration keeps the UNIQUE branch.
            new_constraints=(_freeze(declaration),),
            new_constraint_declarations=(declaration,),
        )
    )
    assert answer.state == "actions"
    action = answer.operations[0].action
    assert isinstance(action, AddTableConstraintAction)
    assert action.constraint is declaration
    assert isinstance(action.constraint.branch, TableUniqueConstraint)
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` ADD CONSTRAINT `uq_created` UNIQUE (`created_at`)"
    ]


def test_constraint_add_preserves_primary_key_branch_from_live_declaration():
    dialect = _dialect()
    declaration = TableConstraint(
        dialect, branch=TablePrimaryKeyConstraint(dialect, ["id"]), name="pk_id"
    )
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(
            table_name="events",
            new_constraints=(_freeze(declaration),),
            new_constraint_declarations=(declaration,),
        )
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0].action.constraint.branch, TablePrimaryKeyConstraint)
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` ADD CONSTRAINT `pk_id` PRIMARY KEY (`id`)"
    ]


def test_constraint_add_of_all_spellable_kinds_from_live_declarations():
    dialect = _dialect()
    check = TableConstraint(
        dialect,
        branch=TableCheckConstraint(
            dialect,
            ComparisonPredicate(
                dialect, ">=", Column(dialect, "age"), Parameter(dialect, 0, inline=True)
            ),
        ),
        name="ck_age",
    )
    foreign_key = TableConstraint(
        dialect,
        branch=TableForeignKeyConstraint(
            dialect, ["user_id"], (Table(dialect, "users"), ["id"]), on_delete="CASCADE"
        ),
        name="fk_user",
    )
    for declaration, expected in (
        (check, "ALTER TABLE `events` ADD CONSTRAINT `ck_age` CHECK (`age` >= 0)"),
        (
            foreign_key,
            "ALTER TABLE `events` ADD CONSTRAINT `fk_user` FOREIGN KEY (`user_id`) "
            "REFERENCES `users` (`id`) ON DELETE CASCADE",
        ),
    ):
        answer = dialect.suggest_table_constraint_change(
            TableConstraintChangeSuggestion(
                table_name="events",
                new_constraints=(_freeze(declaration),),
                new_constraint_declarations=(declaration,),
            )
        )
        assert answer.state == "actions"
        assert _sql(answer.operations) == [expected]


def test_check_constraint_add_is_gated_at_the_10_2_1_floor():
    for version, expected_state in (((13, 1, 1), "actions"), ((10, 1, 4), "unaddressable")):
        dialect = _dialect(version)
        declaration = TableConstraint(
            dialect,
            branch=TableCheckConstraint(
                dialect,
                ComparisonPredicate(
                    dialect, ">=", Column(dialect, "age"), Parameter(dialect, 0, inline=True)
                ),
            ),
            name="ck_age",
        )
        answer = dialect.suggest_table_constraint_change(
            TableConstraintChangeSuggestion(
                table_name="events",
                new_constraints=(_freeze(declaration),),
                new_constraint_declarations=(declaration,),
            )
        )
        assert answer.state == expected_state


def test_constraint_drop_then_add_uses_both_live_declaration_fields():
    dialect = _dialect()
    old = _unique(dialect, "uq_old", "id")
    new = _unique(dialect, "uq_new", "created_at")
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(
            table_name="events",
            old_constraints=(_freeze(old),),
            new_constraints=(_freeze(new),),
            old_constraint_declarations=(old,),
            new_constraint_declarations=(new,),
        )
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0].action, DropTableConstraintAction)
    assert answer.operations[1].action.constraint is new
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` DROP CONSTRAINT `uq_old`",
        "ALTER TABLE `events` ADD CONSTRAINT `uq_new` UNIQUE (`created_at`)",
    ]


# --- table index change -----------------------------------------------------


def test_index_change_renders_drop_then_add():
    dialect = _dialect()
    assert dialect.supports_alter_table_index_actions() is True
    old = _freeze(IndexDefinition(dialect, "idx_old", ["id"]))
    new = _freeze(IndexDefinition(dialect, "idx_new", ["created_at"]))
    answer = dialect.suggest_table_index_change(
        TableIndexChangeSuggestion(table_name="events", old_indexes=(old,), new_indexes=(new,))
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0].action, DropIndexAction)
    assert isinstance(answer.operations[1].action, AddIndexAction)
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` DROP INDEX `idx_old`",
        "ALTER TABLE `events` ADD INDEX `idx_new` (`created_at`)",
    ]


def test_no_index_change_returns_none():
    dialect = _dialect()
    index = _freeze(IndexDefinition(dialect, "idx_id", ["id"]))
    answer = dialect.suggest_table_index_change(
        TableIndexChangeSuggestion(table_name="events", old_indexes=(index,), new_indexes=(index,))
    )
    assert answer.operations is None


def test_unique_index_add_is_refused_because_add_index_action_ignores_unique():
    dialect = _dialect()
    unique = _freeze(IndexDefinition(dialect, "uq_idx", ["id"], unique=True))
    answer = dialect.suggest_table_index_change(
        TableIndexChangeSuggestion(table_name="events", new_indexes=(unique,))
    )
    assert answer.operations is False
    # Evidence: the node's formatter has no UNIQUE slot, so emitting one would
    # silently downgrade a unique index to a plain one.
    sql, _ = AddIndexAction(dialect, IndexDefinition(dialect, "x", ["id"], unique=True)).to_sql()
    assert sql == "ADD INDEX `x` (`id`)"
    assert answer.alternatives == (
        ChangePointFallback.SEPARATE_STATEMENT,
        ChangePointFallback.REBUILD,
    )
    assert answer.reason == UNSUPPORTED_INDEX_REASON
    assert "create the index with CREATE INDEX in a migration" in answer.reason
    assert "rebuild the table with the target indexes" in answer.reason


def test_drop_index_if_exists_follows_the_dialect_probe():
    dialect = _dialect()
    assert dialect.supports_index_if_exists() is True
    index = _freeze(IndexDefinition(dialect, "idx_id", ["id"], if_exists=True))
    answer = dialect.suggest_table_index_change(
        TableIndexChangeSuggestion(table_name="events", old_indexes=(index,))
    )
    assert answer.state == "actions"
    assert _sql(answer.operations) == ["ALTER TABLE `events` DROP INDEX IF EXISTS `idx_id`"]

    monkeypatched = _dialect()
    monkeypatched.supports_index_if_exists = lambda: False
    assert (
        monkeypatched.suggest_table_index_change(
            TableIndexChangeSuggestion(table_name="events", old_indexes=(index,))
        ).operations
        is False
    )


def test_index_change_is_gated_by_alter_table_index_actions(monkeypatch):
    dialect = _dialect()
    monkeypatch.setattr(dialect, "supports_alter_table_index_actions", lambda: False)
    answer = dialect.suggest_table_index_change(
        TableIndexChangeSuggestion(
            table_name="events", new_indexes=(_freeze(IndexDefinition(dialect, "i", ["id"])),)
        )
    )
    assert answer.operations is False
    assert answer.alternatives == (ChangePointFallback.SEPARATE_STATEMENT,)
    assert answer.reason == NO_INDEX_ACTIONS_REASON
    assert "Run CREATE INDEX / DROP INDEX outside ALTER TABLE" in answer.reason


def test_enriched_index_declarations_do_not_change_the_index_answer():
    dialect = _dialect()
    old = IndexDefinition(dialect, "idx_old", ["id"])
    new = IndexDefinition(dialect, "idx_new", ["created_at"])
    answer = dialect.suggest_table_index_change(
        TableIndexChangeSuggestion(
            table_name="events",
            old_indexes=(_freeze(old),),
            new_indexes=(_freeze(new),),
            old_index_declarations=(old,),
            new_index_declarations=(new,),
        )
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0].action, DropIndexAction)
    assert isinstance(answer.operations[1].action, AddIndexAction)
    assert _sql(answer.operations) == [
        "ALTER TABLE `events` DROP INDEX `idx_old`",
        "ALTER TABLE `events` ADD INDEX `idx_new` (`created_at`)",
    ]


# --- partition scheme change ------------------------------------------------


def _partition_projection(dialect, method="RANGE", keys=("id",), **extra):
    fields = {
        "method": method,
        "keys": tuple(Column(dialect, key) for key in keys),
    }
    fields.update(extra)
    return _projection(dialect, fields)


def _definition(dialect, name, bound):
    from rhosocial.activerecord.backend.expression.statements import PartitionDefinitionExpression

    return PartitionDefinitionExpression(
        dialect, name, less_than=(MariaDBPartitionValue(dialect, bound),)
    )


def test_partition_scheme_change_removes_partitioning():
    dialect = _dialect()
    answer = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events",
            old_partition=_partition_projection(dialect),
            new_partition=None,
        )
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0], MariaDBRemovePartitioningExpression)
    assert _sql(answer.operations) == ["ALTER TABLE `events` REMOVE PARTITIONING"]
    # Official semantics: REMOVE PARTITIONING leaves the data unaffected.
    assert any(
        "REMOVE PARTITIONING removes all partitioning" in line for line in NON_DESTRUCTIVE_EVIDENCE
    )


def test_adding_partitioning_to_an_existing_table_is_refused():
    dialect = _dialect()
    answer = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events", new_partition=_partition_projection(dialect)
        )
    )
    assert answer.operations is False
    assert "ALTER TABLE ... PARTITION BY" in ADD_SCHEME_UNSUPPORTED_REASON


def test_method_or_key_change_is_refused_with_rebuild_evidence():
    dialect = _dialect()
    for old, new in (
        (_partition_projection(dialect, "RANGE"), _partition_projection(dialect, "HASH")),
        (_partition_projection(dialect, "RANGE"), _partition_projection(dialect, "RANGE", ("ts",))),
    ):
        answer = dialect.suggest_partition_scheme_change(
            PartitionSchemeChangeSuggestion(
                table_name="events", old_partition=old, new_partition=new
            )
        )
        assert answer.operations is False
    assert "cannot convert" in REBUILD_UNSUPPORTED_REASON


def test_identical_partition_projection_returns_none():
    dialect = _dialect()
    scheme = _partition_projection(dialect)
    answer = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events", old_partition=scheme, new_partition=scheme
        )
    )
    assert answer.operations is None


def test_partition_definition_change_reuses_add_but_refuses_unauthorized_drop():
    dialect = _dialect()
    p0, p1, p2 = (
        _definition(dialect, name, bound) for name, bound in (("p0", 10), ("p1", 20), ("p2", 30))
    )
    full = _partition_projection(dialect, definitions=(p0, p1, p2))
    shorter = _partition_projection(dialect, definitions=(p1, p2))
    grown = _partition_projection(dialect, definitions=(p0, p1, p2, _definition(dialect, "p3", 40)))

    # "p0" missing from the new definition is not permission to discard its
    # rows; DROP PARTITION needs an explicit retention cutoff.
    dropped = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events", old_partition=full, new_partition=shorter
        )
    )
    assert dropped.operations is False
    assert dropped.state == "unaddressable"
    assert "retention cutoff" in PARTITION_REMOVAL_UNSUPPORTED_REASON
    assert "scheme-change point does not carry that authorization" in (
        PARTITION_REMOVAL_UNSUPPORTED_REASON
    )

    added = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events", old_partition=full, new_partition=grown
        )
    )
    assert added.state == "actions"
    assert _sql(added.operations) == [
        "ALTER TABLE `events` ADD PARTITION (PARTITION `p3` VALUES LESS THAN (40))"
    ]
    assert any(line.startswith("ADD PARTITION adds") for line in NON_DESTRUCTIVE_EVIDENCE)


def test_partition_retention_is_only_cutoff_driven():
    dialect = _dialect()
    p0, p1, p2 = (
        _definition(dialect, name, bound) for name, bound in (("p0", 10), ("p1", 20), ("p2", 30))
    )
    full = _partition_projection(dialect, definitions=(p0, p1, p2))
    shorter = _partition_projection(dialect, definitions=(p1, p2))
    with_cutoff = _partition_projection(dialect, definitions=(p1, p2), cutoff=15)

    without = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events", old_partition=full, new_partition=shorter
        )
    )
    with_cut = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events", old_partition=full, new_partition=with_cutoff
        )
    )
    assert without.operations is False
    assert isinstance(with_cut.operations[0], MariaDBDropPartitionExpression)
    assert _sql(with_cut.operations) == ["ALTER TABLE `events` DROP PARTITION `p0`"]
    # Retention is cutoff-driven: without one the answer is a refusal, never
    # a blanket drop, and the refusal carries the fallback and the reason.
    answer = dialect.suggest_partition_retention(
        PartitionRetentionRequest(
            PartitionStrategy.RANGE, table=None, definitions=(p0,), cutoff=None
        )
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert answer.operations == ()
    assert any(
        "cutoff" in report.reason
        for report in answer.property_reports
        if report.reason
    )


def test_hash_partition_count_shrink_reuses_coalesce():
    dialect = _dialect()
    old = _partition_projection(dialect, method="HASH", partitions_count=5)
    new = _partition_projection(dialect, method="HASH", partitions_count=3)
    answer = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(table_name="events", old_partition=old, new_partition=new)
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0], MariaDBCoalescePartitionExpression)
    assert _sql(answer.operations) == ["ALTER TABLE `events` COALESCE PARTITION 2"]
    # Official semantics: COALESCE merges the removed partitions' rows into
    # the remaining ones, so it does not discard data the way DROP does.
    assert any(
        "COALESCE PARTITION reduces" in line and "merged" in line
        for line in NON_DESTRUCTIVE_EVIDENCE
    )


def test_enriched_partition_declarations_do_not_change_the_partition_answer():
    dialect = _dialect()
    old = _partition_projection(dialect)
    live = PartitionClause(dialect, "RANGE", [Column(dialect, "id")])
    answer = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events",
            old_partition=old,
            new_partition=None,
            old_partition_declaration=live,
            new_partition_declaration=None,
        )
    )
    assert answer.state == "actions"
    assert isinstance(answer.operations[0], MariaDBRemovePartitioningExpression)
    assert _sql(answer.operations) == ["ALTER TABLE `events` REMOVE PARTITIONING"]

    grown = _partition_projection(dialect, definitions=(_definition(dialect, "p0", 10),))
    answer = dialect.suggest_partition_scheme_change(
        PartitionSchemeChangeSuggestion(
            table_name="events",
            old_partition=None,
            new_partition=grown,
            old_partition_declaration=None,
            new_partition_declaration=live,
        )
    )
    # Adding partitioning to an existing table stays refused, live field or not.
    assert answer.operations is False


# --- refusal evidence -------------------------------------------------------


_METHODS = {
    "column_reorder": "suggest_column_reorder",
    "constraint_change": "suggest_table_constraint_change",
    "index_change": "suggest_table_index_change",
    "partition_scheme_change": "suggest_partition_scheme_change",
}

_REQUESTED_PROPERTIES = {
    "column_reorder": ("table_name", "old_fields", "new_fields"),
    "constraint_change": (
        "table_name",
        "old_constraint_declarations",
        "new_constraint_declarations",
    ),
    "index_change": ("table_name", "old_index_declarations", "new_index_declarations"),
    "partition_scheme_change": (
        "table_name",
        "old_partition_declaration",
        "new_partition_declaration",
    ),
}

#: The closed ``alternatives`` vocabulary each point speaks.
_ALTERNATIVE_TYPES = {
    "column_reorder": ChangePointFallback,
    "constraint_change": ChangePointFallback,
    "index_change": ChangePointFallback,
    "partition_scheme_change": ChangePointFallback,
}


def _assert_refusal(answer, label):
    """An explicit refusal names why, what else is possible, and every property."""
    assert answer.operations is False
    assert answer.state == "unaddressable"
    assert answer.reason.strip(), f"{label} refused without a reason"
    assert answer.alternatives, f"{label} refused without naming an alternative"
    # ``alternatives`` is a closed vocabulary; a refusal never names free text.
    fallback = _ALTERNATIVE_TYPES[label]
    assert all(
        isinstance(alternative, fallback) for alternative in answer.alternatives
    ), f"{label} named an alternative outside the enumerated vocabulary"
    requested = _REQUESTED_PROPERTIES[label]
    assert [report.name for report in answer.property_reports] == list(requested)
    assert all(report.honoured is False for report in answer.property_reports)
    assert all(report.reason == answer.reason for report in answer.property_reports)


def test_each_change_point_refusal_reports_the_properties_it_read():
    dialect = _dialect()
    cases = (
        (
            "column_reorder",
            ColumnReorderSuggestion(
                old_order=("id", "created_at"),
                new_order=("created_at", "id"),
            ),
        ),
        (
            "column_reorder",
            ColumnReorderSuggestion(
                table_name="events",
                old_order=("id", "created_at"),
                new_order=("created_at", "id"),
                new_fields=_columns(dialect, ("created_at",)),
            ),
        ),
        (
            "constraint_change",
            TableConstraintChangeSuggestion(
                table_name="events",
                new_constraints=(_freeze(_unique(dialect, "uq_created", "created_at")),),
            ),
        ),
        (
            "constraint_change",
            TableConstraintChangeSuggestion(
                table_name="events",
                old_constraints=(
                    TableConstraint(
                        dialect,
                        branch=TableUniqueConstraint(dialect, ["id"]),
                    ),
                ),
            ),
        ),
        (
            "index_change",
            TableIndexChangeSuggestion(
                table_name="events",
                new_indexes=(_freeze(IndexDefinition(dialect, "uq_idx", ["id"], unique=True)),),
            ),
        ),
        (
            "index_change",
            TableIndexChangeSuggestion(
                new_indexes=(_freeze(IndexDefinition(dialect, "idx_id", ["id"])),),
            ),
        ),
        (
            "partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events", new_partition=_partition_projection(dialect)
            ),
        ),
        (
            "partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events",
                old_partition=_partition_projection(dialect, "RANGE"),
                new_partition=_partition_projection(dialect, "HASH"),
            ),
        ),
        (
            "partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events",
                old_partition=_partition_projection(dialect, definitions=(object(),)),
                new_partition=_partition_projection(
                    dialect, definitions=(object(), _definition(dialect, "p1", 20))
                ),
            ),
        ),
        (
            "partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events",
                old_partition=_partition_projection(
                    dialect, method="HASH", definitions=(_definition(dialect, "p0", 10),)
                ),
                new_partition=_partition_projection(
                    dialect,
                    method="HASH",
                    definitions=(
                        _definition(dialect, "p0", 10),
                        _definition(dialect, "p1", 20),
                    ),
                ),
            ),
        ),
        (
            "partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events",
                old_partition=_partition_projection(
                    dialect,
                    definitions=(
                        _definition(dialect, "p0", 10),
                        _definition(dialect, "p1", 20),
                    ),
                ),
                new_partition=_partition_projection(
                    dialect, definitions=(_definition(dialect, "p1", 20),)
                ),
            ),
        ),
    )
    for label, point in cases:
        answer = getattr(dialect, _METHODS[label])(point)
        _assert_refusal(answer, label)


def test_change_point_capability_gates_report_refusals(monkeypatch):
    dialect = _dialect()
    monkeypatch.setattr(dialect, "supports_modify_column", lambda: False)
    reorder = ColumnReorderSuggestion(
        table_name="events",
        old_order=("id", "created_at"),
        new_order=("created_at", "id"),
        new_fields=_columns(dialect, ("id", "created_at")),
    )
    refused = dialect.suggest_column_reorder(reorder)
    assert refused.alternatives == (ChangePointFallback.REBUILD,)
    assert refused.reason == REORDER_NO_MODIFY_COLUMN_REASON
    assert "Rebuild the table with the target column order" in REORDER_NO_MODIFY_COLUMN_REASON
    _assert_refusal(refused, "column_reorder")

    monkeypatch.setattr(dialect, "supports_add_constraint", lambda: False)
    constraint = TableConstraintChangeSuggestion(
        table_name="events", new_constraint_declarations=(_unique(dialect, "uq_new", "x"),)
    )
    _assert_refusal(dialect.suggest_table_constraint_change(constraint), "constraint_change")

    monkeypatch.setattr(dialect, "supports_alter_table_index_actions", lambda: False)
    index = TableIndexChangeSuggestion(
        table_name="events",
        new_indexes=(_freeze(IndexDefinition(dialect, "idx_new", ["x"])),),
    )
    _assert_refusal(dialect.suggest_table_index_change(index), "index_change")

    monkeypatch.setattr(dialect, "supports_remove_partitioning", lambda: False)
    scheme = PartitionSchemeChangeSuggestion(
        table_name="events",
        old_partition=_partition_projection(dialect),
        new_partition=None,
    )
    _assert_refusal(dialect.suggest_partition_scheme_change(scheme), "partition_scheme_change")


def test_a_refusal_keeps_the_point_it_was_asked_about():
    dialect = _dialect()
    point = ColumnReorderSuggestion(
        table_name="events",
        old_order=("id", "created_at"),
        new_order=("created_at", "id"),
        reordered_columns=("id", "created_at"),
    )
    answer = dialect.suggest_column_reorder(point)
    assert answer.table_name == point.table_name
    assert answer.old_order == point.old_order
    assert answer.new_order == point.new_order
    assert answer.reordered_columns == point.reordered_columns


def test_an_unnamed_point_names_the_supply_field_fallback():
    """A missing table name is a missing named fact, not a rebuild."""
    dialect = _dialect()
    for answer, label, reason in (
        (
            dialect.suggest_column_reorder(
                ColumnReorderSuggestion(
                    old_order=("id", "created_at"), new_order=("created_at", "id")
                )
            ),
            "column_reorder",
            REORDER_NO_TABLE_REASON,
        ),
        (
            dialect.suggest_table_constraint_change(
                TableConstraintChangeSuggestion(
                    new_constraint_declarations=(_unique(dialect, "uq_new", "x"),)
                )
            ),
            "constraint_change",
            CONSTRAINT_NO_TABLE_REASON,
        ),
        (
            dialect.suggest_table_index_change(
                TableIndexChangeSuggestion(
                    new_indexes=(_freeze(IndexDefinition(dialect, "idx_new", ["x"])),)
                )
            ),
            "index_change",
            INDEX_NO_TABLE_REASON,
        ),
    ):
        assert answer.operations is False, label
        assert answer.alternatives == (ChangePointFallback.SUPPLY_FIELD,), label
        assert answer.reason == reason, label
        assert "Supply the target table name" in reason, label


def test_an_unrenderable_drop_names_the_migration_fallback():
    """A drop the node set cannot render points at a migration step."""
    dialect = _dialect()
    # DROP INDEX needs a name, and ``IF EXISTS`` only when the dialect allows it.
    nameless = _freeze(IndexDefinition(dialect, "", ["id"]))
    answer = dialect.suggest_table_index_change(
        TableIndexChangeSuggestion(table_name="events", old_indexes=(nameless,))
    )
    assert answer.operations is False
    assert answer.alternatives == (ChangePointFallback.MIGRATION, ChangePointFallback.REBUILD)
    assert "Drop the index by its exact name in a migration" in answer.reason
    assert "create the index with CREATE INDEX in a migration" in answer.reason
    assert "rebuild the table with the target indexes" in answer.reason

    # A FOREIGN KEY removal below the DROP CONSTRAINT floor has no node at all.
    reference = _projection(
        dialect,
        {
            "name": "fk_x",
            "branch": _projection(
                dialect,
                {
                    "columns": ["x"],
                    "references": [
                        _projection(dialect, {"name": "others"}),
                        ["id"],
                    ],
                },
            ),
        },
    )
    old_floor = _dialect(version=(10, 2, 0))
    assert old_floor.supports_drop_constraint() is False
    answer = old_floor.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(table_name="events", old_constraints=(reference,))
    )
    assert answer.operations is False
    assert answer.alternatives == (ChangePointFallback.MIGRATION, ChangePointFallback.REBUILD)
    assert "Drop the constraint by its exact name in a migration" in answer.reason
    assert "rebuild the table with the target constraints" in answer.reason


def test_a_constraint_add_the_dialect_cannot_spell_is_refused(monkeypatch):
    dialect = _dialect()
    monkeypatch.setattr(dialect, "supports_add_constraint", lambda: False)
    answer = dialect.suggest_table_constraint_change(
        TableConstraintChangeSuggestion(
            table_name="events", new_constraint_declarations=(_unique(dialect, "uq_new", "x"),)
        )
    )
    assert answer.operations is False
    assert answer.alternatives == (ChangePointFallback.MIGRATION,)
    assert answer.reason == NO_ADD_CONSTRAINT_REASON
    assert "Declare the constraint in a migration" in NO_ADD_CONSTRAINT_REASON


# --- structural safety guard ------------------------------------------------


#: Node classes that destroy a whole table/schema regardless of SQL spelling.
_DESTRUCTIVE_CLASS_NAMES = frozenset(
    {"DropTableStatement", "DropSchemaStatement", "DropDatabaseStatement"}
)
#: Destructive DDL keywords, matched against every rendered statement.
_DESTRUCTIVE_SQL = re.compile(r"\bDROP\s+(TABLE|SCHEMA|DATABASE|PARTITION)\b", re.I)


def _assert_no_unauthorized_data_loss(label, operations, drop_partition_authorized=False):
    """Check a returned chain by node class name *and* by rendered SQL.

    A change point is a declaration diff, not a delete authorization. Only a
    point carrying a retention cutoff authorizes DROP PARTITION; DROP TABLE
    and DROP SCHEMA are never authorized by any of the four points.
    """
    for operation in operations:
        name = type(operation).__name__
        assert name not in _DESTRUCTIVE_CLASS_NAMES, (label, name)
        assert not (name == "MariaDBDropPartitionExpression" and not drop_partition_authorized), (
            label,
            name,
        )
        sql, _ = operation.to_sql()
        match = _DESTRUCTIVE_SQL.search(sql)
        if match is not None:
            assert match.group(1).upper() == "PARTITION" and drop_partition_authorized, (
                label,
                name,
                sql,
            )


def test_no_change_plan_chain_carries_unauthorized_data_loss():
    """Every actionable answer is data-preserving unless the point authorizes it."""
    dialect = _dialect()
    p0, p1, p2 = (
        _definition(dialect, name, bound) for name, bound in (("p0", 10), ("p1", 20), ("p2", 30))
    )
    full = _partition_projection(dialect, definitions=(p0, p1, p2))
    shorter = _partition_projection(dialect, definitions=(p1, p2))
    with_cutoff = _partition_projection(dialect, definitions=(p1, p2), cutoff=15)
    grown = _partition_projection(dialect, definitions=(p0, p1, p2, _definition(dialect, "p3", 40)))

    # One case per protocol, plus every partition-scheme chain shape. The last
    # field records whether that point carries an explicit retention cutoff.
    cases = (
        (
            "column_reorder",
            "suggest_column_reorder",
            ColumnReorderSuggestion(
                table_name="events",
                old_order=("id", "created_at"),
                new_order=("created_at", "id"),
                reordered_columns=("id", "created_at"),
                new_fields=_columns(dialect, ("id", "created_at")),
            ),
            False,
        ),
        (
            "constraint_change",
            "suggest_table_constraint_change",
            TableConstraintChangeSuggestion(
                table_name="events",
                old_constraints=(_unique(dialect, "uq_old", "id"),),
                new_constraints=(_unique(dialect, "uq_new", "created_at"),),
            ),
            False,
        ),
        (
            "constraint_change_with_live_declarations",
            "suggest_table_constraint_change",
            TableConstraintChangeSuggestion(
                table_name="events",
                new_constraint_declarations=(_unique(dialect, "uq_live", "created_at"),),
            ),
            False,
        ),
        (
            "index_change",
            "suggest_table_index_change",
            TableIndexChangeSuggestion(
                table_name="events",
                old_indexes=(_freeze(IndexDefinition(dialect, "idx_old", ["id"])),),
                new_indexes=(_freeze(IndexDefinition(dialect, "idx_new", ["created_at"])),),
            ),
            False,
        ),
        (
            "partition_scheme_remove",
            "suggest_partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events", old_partition=full, new_partition=None
            ),
            False,
        ),
        (
            "partition_scheme_shrink_without_cutoff",
            "suggest_partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events", old_partition=full, new_partition=shorter
            ),
            False,
        ),
        (
            "partition_scheme_shrink_with_cutoff",
            "suggest_partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events", old_partition=full, new_partition=with_cutoff
            ),
            True,
        ),
        (
            "partition_scheme_grow",
            "suggest_partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events", old_partition=full, new_partition=grown
            ),
            False,
        ),
        (
            "partition_scheme_coalesce",
            "suggest_partition_scheme_change",
            PartitionSchemeChangeSuggestion(
                table_name="events",
                old_partition=_partition_projection(dialect, method="HASH", partitions_count=5),
                new_partition=_partition_projection(dialect, method="HASH", partitions_count=3),
            ),
            False,
        ),
    )

    seen_classes = set()
    authorized_drops = 0
    for label, method, point, authorized in cases:
        answer = getattr(dialect, method)(point)
        operations = answer.operations if isinstance(answer.operations, tuple) else ()
        _assert_no_unauthorized_data_loss(label, operations, authorized)
        for operation in operations:
            seen_classes.add(type(operation).__name__)
            sql, _ = operation.to_sql()
            if "DROP PARTITION" in sql:
                assert authorized, (label, sql)
                authorized_drops += 1

    # Guard against a vacuous pass: the chains checked must include each
    # supported shape, and exactly one point-authorized DROP PARTITION.
    assert {
        "AlterTableStatement",
        "MariaDBAddPartitionExpression",
        "MariaDBCoalescePartitionExpression",
        "MariaDBDropPartitionExpression",
        "MariaDBRemovePartitioningExpression",
    }.issubset(seen_classes)
    assert authorized_drops == 1
