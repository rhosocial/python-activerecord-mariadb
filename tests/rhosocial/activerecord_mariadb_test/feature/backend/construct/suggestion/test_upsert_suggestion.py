# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/suggestion/test_upsert_suggestion.py
"""MariaDB's upsert answer and the proposed-value spelling, offline.

``ON DUPLICATE KEY UPDATE`` fires on any unique violation, so every accepted
request is the duplicate-key clause with an implicit target. A named target, a
``DO NOTHING`` and a guarded update are refused because MariaDB cannot honour
those intents; a view is refused because it is not assumed writable. Refusals
are values, so nothing here expects an exception. The rendering test builds the
clause and the statement by hand and asserts the ``VALUES(col)`` spelling.
"""

import pytest
from rhosocial.activerecord.backend.expression import (
    InsertStatement,
    OnConflictClause,
    Parameter,
    ProposedValue,
    ValuesSource,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.suggestion import (
    ConflictAction,
    ObjectKind,
    SuggestionAnswerStatus,
    UpsertFallback,
    UpsertMechanism,
    UpsertRequest,
    UpsertSuggestion,
    UpsertSuggestionSupport,
    UpsertTargetMode,
)


@pytest.fixture
def dialect():
    return MariaDBDialect(version=(10, 6, 0))


def _request(**kwargs):
    return UpsertRequest(**kwargs)


class TestUpsertAnswer:
    """The one plan MariaDB returns, and the intents it refuses."""

    def test_the_dialect_answers_the_upsert_protocol(self, dialect):
        assert isinstance(dialect, UpsertSuggestionSupport)

    def test_a_targetless_do_update_is_satisfied(self, dialect):
        """The clause fires on any unique violation, so it reports IMPLICIT."""
        answer = dialect.suggest_upsert(
            _request(action=ConflictAction.DO_UPDATE, update_columns=("name",))
        )

        assert isinstance(answer, UpsertSuggestion)
        assert answer.status is SuggestionAnswerStatus.SATISFIED
        assert answer.mechanism is UpsertMechanism.DUPLICATE_KEY_CLAUSE
        assert answer.target_mode is UpsertTargetMode.IMPLICIT

    def test_a_named_target_is_refused(self, dialect):
        """The clause cannot name a uniqueness, so the intent is refused."""
        answer = dialect.suggest_upsert(
            _request(
                action=ConflictAction.DO_UPDATE,
                target=("email",),
                update_columns=("name",),
            )
        )

        assert answer.status is SuggestionAnswerStatus.REFUSED
        assert answer.mechanism is None
        assert answer.target_mode is None
        assert "cannot name" in answer.reason

    def test_a_named_constraint_is_refused(self, dialect):
        """There is no ON CONSTRAINT form; a constraint target is refused."""
        answer = dialect.suggest_upsert(
            _request(
                action=ConflictAction.DO_UPDATE,
                constraint="ux_users_email",
                update_columns=("name",),
            )
        )

        assert answer.status is SuggestionAnswerStatus.REFUSED
        assert answer.mechanism is None
        assert "constraint" in answer.reason

    def test_do_nothing_is_refused(self, dialect):
        """INSERT IGNORE also downgrades unrelated errors to warnings."""
        answer = dialect.suggest_upsert(_request(action=ConflictAction.DO_NOTHING))

        assert answer.status is SuggestionAnswerStatus.REFUSED
        assert answer.mechanism is None
        assert "INSERT IGNORE" in answer.reason

    def test_a_guarded_update_is_refused(self, dialect):
        """The update branch has no WHERE, so the predicate would be dropped."""
        answer = dialect.suggest_upsert(
            _request(
                action=ConflictAction.DO_UPDATE,
                update_columns=("name",),
                guarded_update=True,
            )
        )

        assert answer.status is SuggestionAnswerStatus.REFUSED
        assert answer.mechanism is None
        assert "WHERE" in answer.reason

    def test_a_view_is_refused_as_not_writable(self, dialect):
        answer = dialect.suggest_upsert(
            _request(action=ConflictAction.DO_NOTHING, object_kind=ObjectKind.VIEW)
        )

        assert answer.status is SuggestionAnswerStatus.REFUSED
        assert answer.alternatives == (UpsertFallback.WRITABLE_OBJECT,)

    def test_a_guard_on_do_nothing_is_impossible_to_request(self):
        """The request itself rejects a guard on DO NOTHING before the dialect."""
        with pytest.raises(ValueError, match="guard"):
            _request(action=ConflictAction.DO_NOTHING, guarded_update=True)


class TestProposedValueSpelling:
    """MariaDB has no ``excluded`` pseudo-relation."""

    def test_it_formats_as_values_of_the_named_column(self, dialect):
        assert dialect.format_proposed_value(ProposedValue(dialect, "name")) == (
            "VALUES(`name`)",
            (),
        )

    def test_it_renders_inside_an_on_duplicate_key_update(self, dialect):
        source = ValuesSource(
            dialect, values_list=[[Parameter(dialect, 1), Parameter(dialect, "new")]]
        )
        clause = OnConflictClause(
            dialect,
            None,
            update_assignments={"name": ProposedValue(dialect, "name")},
        )
        expr = InsertStatement(
            dialect,
            into=Table(dialect, "users"),
            columns=["id", "name"],
            source=source,
            on_conflict=clause,
        )

        sql, params = expr.to_sql()

        assert sql == (
            "INSERT INTO `users` (`id`, `name`) VALUES (%s, %s) "
            "ON DUPLICATE KEY UPDATE `name` = VALUES(`name`)"
        )
        assert params == (1, "new")
