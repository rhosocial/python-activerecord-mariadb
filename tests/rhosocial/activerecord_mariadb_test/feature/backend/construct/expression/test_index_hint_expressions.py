# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/expression/test_index_hint_expressions.py
"""Old-style index hints on a MariaDB table reference.

Phase 1 of the index-hint work: ``USE|FORCE|IGNORE INDEX|KEY [FOR {JOIN|ORDER
BY|GROUP BY}] (index_list)`` written after ``tbl_name [[AS] alias]``. Nothing
here touches a server: the node collects, the MariaDB dialect formats, and a
dialect without the formatter refuses.

MariaDB 12.1's index-level optimizer hints (``/*+ INDEX(t idx) */``) are a
separate phase and are deliberately not covered.
"""

import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import Column, QueryStatement
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.query_parts import (
    JoinClause,
    JoinType,
    PartitionSelection,
)
from rhosocial.activerecord.backend.expression_registry import (
    deserialize,
    serialize,
    serialize_json,
)
from rhosocial.activerecord.backend.impl.dummy.dialect import DummyDialect
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBIndexHint,
    MariaDBIndexHintAction,
    MariaDBIndexHintScope,
    MariaDBIndexHintedRelationRef,
)
from rhosocial.activerecord.backend.impl.mariadb.expression_registry import (
    MARIADB_EXPRESSION_REGISTRY,
)
from rhosocial.activerecord.backend.impl.mariadb.mixins import MariaDBIndexHintMixin
from rhosocial.activerecord.backend.impl.mariadb.protocols import MariaDBIndexHintSupport
from rhosocial.activerecord.backend.impl.sqlite.dialect import SQLiteDialect

KIND = "mariadb_index_hinted_relation_ref"


def _dialect() -> MariaDBDialect:
    return MariaDBDialect(version=(10, 6, 0))


def _table(dialect: MariaDBDialect, name: str = "orders") -> Table:
    return Table(dialect, name)


def _hint(
    action: str = "USE",
    scope: str = "JOIN",
    indexes: tuple = ("idx_a",),
    primary_key: bool = False,
) -> MariaDBIndexHint:
    return MariaDBIndexHint(
        action=action,
        scope=scope,
        indexes=indexes,
        primary_key=primary_key,
    )


def _ref(dialect: MariaDBDialect, **kwargs) -> MariaDBIndexHintedRelationRef:
    kwargs.setdefault("index_hints", [_hint()])
    return MariaDBIndexHintedRelationRef(
        dialect,
        _table(dialect, kwargs.pop("table_name", "orders")),
        **kwargs,
    )


class _PartitionCapableMariaDBDialect(MariaDBDialect):
    """A dialect that admits SELECT partition selection.

    The backend answers ``supports_partition_selection_select`` with core's
    default (False), so the ordering test cannot reach the partition clause
    through the shipped dialect. This stub adds only that one answer, so the
    test checks *ordering* without changing a capability this backend publishes.
    """

    def supports_partition_selection_select(self) -> bool:
        return True


# --- rendering ------------------------------------------------------------


def test_a_reference_without_an_alias_renders_the_hint_after_the_table():
    dialect = _dialect()
    sql, params = _ref(dialect).to_sql()

    assert sql == "`orders` USE INDEX FOR JOIN (`idx_a`)"
    assert params == ()


def test_the_alias_precedes_the_hint():
    dialect = _dialect()
    sql, params = _ref(dialect, alias="o").to_sql()

    assert sql == "`orders` AS `o` USE INDEX FOR JOIN (`idx_a`)"
    assert params == ()


def test_partition_then_alias_then_hint():
    dialect = _PartitionCapableMariaDBDialect(version=(10, 6, 0))
    ref = MariaDBIndexHintedRelationRef(
        dialect,
        Table(dialect, "orders", catalog_name="shop"),
        alias="o",
        partition=PartitionSelection(dialect, names=("p0",)),
        index_hints=[_hint("FORCE", "JOIN")],
    )
    sql, params = ref.to_sql()

    # MariaDB's grammar puts PARTITION before the alias and the hint list
    # after it: tbl_name [[AS] alias] [index_hint_list].
    assert sql == "`shop`.`orders` PARTITION (`p0`) AS `o` FORCE INDEX FOR JOIN (`idx_a`)"
    assert params == ()


def test_multiple_hints_are_space_separated():
    dialect = _dialect()
    ref = _ref(
        dialect,
        index_hints=[
            _hint("USE", "JOIN", ("idx_a", "idx_b")),
            _hint("IGNORE", "ORDER BY", ("idx_c",)),
        ],
    )
    sql, params = ref.to_sql()

    first = "`orders` USE INDEX FOR JOIN (`idx_a`, `idx_b`)"
    second = "IGNORE INDEX FOR ORDER BY (`idx_c`)"
    assert sql == f"{first} {second}"
    assert params == ()


def test_the_primary_key_is_rendered_unquoted():
    dialect = _dialect()
    ref = _ref(dialect, index_hints=[_hint(indexes=(), primary_key=True)])
    sql, params = ref.to_sql()

    # PRIMARY is the keyword in this position, never an identifier.
    assert sql == "`orders` USE INDEX FOR JOIN (PRIMARY)"
    assert "`PRIMARY`" not in sql
    assert params == ()


def test_the_primary_key_and_named_indexes_share_one_list():
    dialect = _dialect()
    ref = _ref(
        dialect,
        index_hints=[_hint(indexes=("idx_a",), primary_key=True)],
    )
    sql, params = ref.to_sql()

    assert sql == "`orders` USE INDEX FOR JOIN (PRIMARY, `idx_a`)"
    assert params == ()


@pytest.mark.parametrize("action", list(MariaDBIndexHintAction))
@pytest.mark.parametrize("scope", list(MariaDBIndexHintScope))
def test_every_action_and_scope_renders_its_word(action, scope):
    dialect = _dialect()
    ref = _ref(dialect, index_hints=[_hint(action, scope, ("idx_a",))])
    sql, params = ref.to_sql()

    assert sql == f"`orders` {action.value} INDEX FOR {scope.value} (`idx_a`)"
    assert params == ()


def test_index_names_are_quoted_and_escaped():
    dialect = _dialect()
    ref = _ref(dialect, index_hints=[_hint(indexes=("weird`name",))])
    sql, _ = ref.to_sql()

    assert sql == "`orders` USE INDEX FOR JOIN (`weird``name`)"


# --- composition ----------------------------------------------------------


def test_a_hinted_reference_renders_inside_a_query_from_clause():
    dialect = _dialect()
    query = QueryStatement(
        dialect,
        select=[Column(dialect, "id")],
        from_=_ref(dialect, alias="o"),
    )
    sql, params = query.to_sql()

    assert sql == "SELECT `id` FROM `orders` AS `o` USE INDEX FOR JOIN (`idx_a`)"
    assert params == ()


def test_a_hinted_reference_renders_as_a_join_side():
    dialect = _dialect()
    left = _ref(
        dialect,
        table_name="customers",
        alias="c",
        index_hints=[_hint("USE", "JOIN", ("idx_c",))],
    )
    right = _ref(dialect, alias="o", index_hints=[_hint("FORCE", "JOIN")])
    join = JoinClause(
        dialect,
        left_table=left,
        right_table=right,
        join_type=JoinType.INNER,
        using=["customer_id"],
    )
    sql, params = join.to_sql()

    left_sql = "`customers` AS `c` USE INDEX FOR JOIN (`idx_c`)"
    right_sql = "`orders` AS `o` FORCE INDEX FOR JOIN (`idx_a`)"
    assert sql == f"{left_sql} INNER JOIN {right_sql} USING (`customer_id`)"
    assert params == ()


# --- construction refusals ------------------------------------------------


def test_an_empty_hint_list_is_refused():
    dialect = _dialect()
    with pytest.raises(ValueError, match="at least one hint"):
        _ref(dialect, index_hints=[])


def test_a_missing_hint_list_is_refused():
    dialect = _dialect()
    with pytest.raises(ValueError, match="NamedRelationRef"):
        MariaDBIndexHintedRelationRef(dialect, _table(dialect))


def test_a_non_list_hint_payload_is_a_type_error():
    dialect = _dialect()
    with pytest.raises(TypeError, match="must be a list"):
        _ref(dialect, index_hints=_hint())


def test_a_wrong_element_type_in_the_hint_list_is_a_type_error():
    dialect = _dialect()
    with pytest.raises(TypeError, match="MariaDBIndexHint instances"):
        _ref(dialect, index_hints=["USE INDEX (idx_a)"])


def test_use_and_force_cannot_be_mixed():
    dialect = _dialect()
    with pytest.raises(ValueError, match="mix USE with FORCE"):
        _ref(dialect, index_hints=[_hint("USE"), _hint("FORCE")])


@pytest.mark.parametrize(
    "actions",
    [
        ("USE", "IGNORE"),
        ("FORCE", "IGNORE"),
        ("USE", "USE"),
        ("FORCE", "FORCE"),
        ("IGNORE", "IGNORE"),
    ],
)
def test_the_legal_combinations_are_accepted(actions):
    dialect = _dialect()
    ref = _ref(dialect, index_hints=[_hint(actions[0]), _hint(actions[1])])

    assert len(ref.index_hints) == 2


def test_an_empty_index_list_without_the_primary_key_is_refused():
    with pytest.raises(ValueError, match="USE INDEX \\(\\)"):
        MariaDBIndexHint(action="USE", scope="JOIN", indexes=())


def test_an_empty_index_list_with_the_primary_key_is_accepted():
    hint = MariaDBIndexHint(action="USE", scope="JOIN", primary_key=True)

    assert hint.indexes == ()
    assert hint.primary_key is True


def test_primary_spelled_as_a_name_is_refused():
    with pytest.raises(ValueError, match="primary_key=True"):
        MariaDBIndexHint(action="USE", scope="JOIN", indexes=("PRIMARY",))


def test_primary_is_refused_in_any_case():
    with pytest.raises(ValueError, match="primary_key=True"):
        MariaDBIndexHint(action="USE", scope="JOIN", indexes=("primary",))


def test_a_blank_index_name_is_refused():
    with pytest.raises(ValueError, match="blank name"):
        MariaDBIndexHint(action="USE", scope="JOIN", indexes=("   ",))


def test_an_index_name_with_surrounding_whitespace_is_refused():
    with pytest.raises(ValueError, match="surrounding whitespace"):
        MariaDBIndexHint(action="USE", scope="JOIN", indexes=(" idx_a ",))


def test_a_non_sequence_index_payload_is_a_type_error():
    with pytest.raises(TypeError, match="sequence of index names"):
        MariaDBIndexHint(action="USE", scope="JOIN", indexes="idx_a")


def test_a_non_str_index_name_is_a_type_error():
    with pytest.raises(TypeError, match="str names"):
        MariaDBIndexHint(action="USE", scope="JOIN", indexes=(1,))


def test_a_non_bool_primary_key_is_a_type_error():
    with pytest.raises(TypeError, match="primary_key must be a bool"):
        MariaDBIndexHint(action="USE", scope="JOIN", primary_key="yes")


@pytest.mark.parametrize("action", ["SKIP", "", None, 1])
def test_an_unknown_action_lists_the_legal_values(action):
    with pytest.raises(ValueError, match="USE, FORCE, IGNORE"):
        MariaDBIndexHint(action=action, scope="JOIN", indexes=("idx_a",))


@pytest.mark.parametrize("scope", ["ALL", "", None, 1])
def test_an_unknown_scope_lists_the_legal_values(scope):
    with pytest.raises(ValueError, match="JOIN, ORDER BY, GROUP BY"):
        MariaDBIndexHint(action="USE", scope=scope, indexes=("idx_a",))


@pytest.mark.parametrize(
    "action,scope",
    [
        (MariaDBIndexHintAction.FORCE, MariaDBIndexHintScope.GROUP_BY),
        ("force", "group by"),
        (" Use ", " order by "),
    ],
)
def test_actions_and_scopes_accept_members_words_and_any_case(action, scope):
    hint = MariaDBIndexHint(action=action, scope=scope, indexes=("idx_a",))

    assert hint.action.value == str(action).strip().upper()
    assert hint.scope.value == str(scope).strip().upper()


def test_the_scope_position_is_mandatory():
    # There is no scope-less form at all: MariaDB would read it as FOR JOIN
    # while MySQL reads it as every scope, so the node refuses the ambiguity
    # rather than defaulting. Leaving the argument out is a TypeError; passing
    # None is a ValueError that lists the scopes.
    with pytest.raises(TypeError):
        MariaDBIndexHint(action="USE", indexes=("idx_a",))
    with pytest.raises(ValueError, match="JOIN, ORDER BY, GROUP BY"):
        MariaDBIndexHint(action="USE", scope=None, indexes=("idx_a",))


def test_for_every_scope_builds_one_hint_per_scope():
    hints = MariaDBIndexHint.for_every_scope("FORCE", ["idx_a"])

    assert [hint.scope for hint in hints] == [
        MariaDBIndexHintScope.JOIN,
        MariaDBIndexHintScope.ORDER_BY,
        MariaDBIndexHintScope.GROUP_BY,
    ]
    assert all(hint.action is MariaDBIndexHintAction.FORCE for hint in hints)
    assert all(hint.indexes == ("idx_a",) for hint in hints)


def test_the_hint_list_is_stored_as_a_tuple():
    dialect = _dialect()
    ref = _ref(dialect, index_hints=[_hint()])

    assert isinstance(ref.index_hints, tuple)


def test_the_hints_survive_aliasing():
    dialect = _dialect()
    ref = _ref(dialect)
    aliased = ref.as_("aliased")

    assert aliased.index_hints == ref.index_hints
    sql, _ = aliased.to_sql()
    assert sql == "`orders` AS `aliased` USE INDEX FOR JOIN (`idx_a`)"


def test_get_params_exposes_the_hints():
    dialect = _dialect()
    ref = _ref(dialect)

    params = ref.get_params()
    assert set(params) == {
        "relation",
        "temporal_options",
        "alias",
        "alias_need_quote",
        "partition",
        "index_hints",
    }
    assert params["index_hints"] == (_hint(),)


# --- identity, registry, serialization ------------------------------------


def test_the_kind_is_the_reserved_backend_spelling():
    # ``MariaDB`` is one word: without the package's reserved token the general
    # derivation would write ``maria_db_index_hinted_relation_ref``.
    assert MariaDBIndexHintedRelationRef.kind() == KIND
    assert MariaDBIndexHintedRelationRef.KIND_RESERVED == ("MariaDB",)


def test_the_registry_resolves_the_kind_to_the_class():
    assert MARIADB_EXPRESSION_REGISTRY.resolve_node(KIND) is MariaDBIndexHintedRelationRef


def test_an_artifact_round_trips_through_the_serialization_codec():
    dialect = _dialect()
    ref = _ref(
        dialect,
        alias="o",
        index_hints=[
            _hint("USE", "JOIN", ("idx_a", "idx_b")),
            _hint("IGNORE", "GROUP BY", (), primary_key=True),
        ],
    )
    artifact = serialize(ref)
    rebuilt = deserialize(artifact, registry=MARIADB_EXPRESSION_REGISTRY)

    assert serialize_json(rebuilt) == serialize_json(ref)
    assert [hint.action for hint in rebuilt.index_hints] == [
        MariaDBIndexHintAction.USE,
        MariaDBIndexHintAction.IGNORE,
    ]
    assert rebuilt.index_hints[1].scope is MariaDBIndexHintScope.GROUP_BY
    assert rebuilt.index_hints[1].primary_key is True


# --- dialect ownership ----------------------------------------------------


def test_the_dialect_satisfies_the_protocol():
    assert isinstance(_dialect(), MariaDBIndexHintSupport)


def test_the_mixin_sits_directly_before_the_mixin_it_extends():
    from rhosocial.activerecord.backend.dialect.mixins import RelationSourceMixin

    mro = MariaDBDialect.__mro__
    position = mro.index(MariaDBIndexHintMixin)
    assert mro[position + 1] is RelationSourceMixin


@pytest.mark.parametrize(
    "foreign_dialect",
    [
        pytest.param(SQLiteDialect, id="sqlite"),
        pytest.param(DummyDialect, id="dummy"),
    ],
)
def test_a_foreign_dialect_refuses_the_node(foreign_dialect):
    dialect = foreign_dialect()
    ref = MariaDBIndexHintedRelationRef(
        dialect,
        Table(dialect, "orders"),
        index_hints=[_hint()],
    )

    with pytest.raises(UnsupportedFeatureError) as caught:
        ref.to_sql()
    assert "format_mariadb_index_hinted_relation" in str(caught.value)
