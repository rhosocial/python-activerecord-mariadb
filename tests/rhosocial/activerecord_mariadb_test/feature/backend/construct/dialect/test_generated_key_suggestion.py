# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/dialect/test_generated_key_suggestion.py
"""MariaDB's generated-key decisions, without a server.

AUTO_INCREMENT is the documented default; IDENTITY and SERIAL are refused by
name with the mechanisms MariaDB really offers; a SEQUENCE preference carries a
plan that consumes the request's namespace and owner. A capability that is
false answers a refusal value, never an exception.
"""

from rhosocial.activerecord.backend.expression.statements import AutoIncrementClause
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    GeneratedKeyOption,
    GeneratedKeyOptions,
    GeneratedKeyPreference,
    GeneratedKeyProperty,
    GeneratedKeyRequest,
    GeneratedKeySuggestion,
    GeneratedMechanism,
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    GeneratedKeySuggestionSupport,
)
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def _request(preference=GeneratedKeyPreference.ANY, **kwargs):
    return GeneratedKeyRequest(
        default_type=IntegerType(), preference=preference, **kwargs
    )


def test_dialect_answers_the_generated_key_protocol(mariadb_dialect):
    assert isinstance(mariadb_dialect, GeneratedKeySuggestionSupport)


def test_any_defaults_to_auto_increment(mariadb_dialect):
    answer = mariadb_dialect.suggest_generated_key(_request())
    assert isinstance(answer, GeneratedKeySuggestion)
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert answer.mechanism is GeneratedMechanism.AUTO_INCREMENT
    assert isinstance(answer.clause, AutoIncrementClause)


def test_identity_is_refused_by_name_never_raised(mariadb_dialect):
    answer = mariadb_dialect.suggest_generated_key(
        _request(GeneratedKeyPreference.IDENTITY)
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert answer.mechanism is GeneratedMechanism.NONE
    assert answer.alternatives
    assert GeneratedMechanism.AUTO_INCREMENT in answer.alternatives
    assert answer.reason


def test_serial_is_refused_with_the_available_mechanisms(mariadb_dialect):
    answer = mariadb_dialect.suggest_generated_key(
        _request(GeneratedKeyPreference.SERIAL)
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.alternatives
    assert GeneratedMechanism.SERIAL not in answer.alternatives


def test_sequence_plan_consumes_namespace_and_owner(mariadb_dialect):
    answer = mariadb_dialect.suggest_generated_key(
        _request(
            GeneratedKeyPreference.SEQUENCE,
            namespace="app",
            owner="users.id",
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.mechanism is GeneratedMechanism.SEQUENCE
    assert answer.sequence is not None
    assert answer.sequence.create is True
    assert answer.sequence.schema == "app"
    assert answer.sequence.owned_by == "users.id"


def test_sequence_below_10_3_is_refused():
    answer = MariaDBDialect(version=(10, 2, 44)).suggest_generated_key(
        _request(GeneratedKeyPreference.SEQUENCE)
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.alternatives


def test_auto_increment_capability_false_is_a_refusal(monkeypatch):
    dialect = MariaDBDialect(version=(10, 6, 0))
    monkeypatch.setattr(dialect, "supports_auto_increment_column", lambda: False)
    answer = dialect.suggest_generated_key(_request())
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.alternatives


def test_property_reports_cover_the_request(mariadb_dialect):
    request = _request(
        options=GeneratedKeyOptions(start=1, increment=1),
        requested=(
            GeneratedKeyProperty.PREFERENCE,
            GeneratedKeyProperty.OPTIONS,
        ),
    )
    answer = mariadb_dialect.suggest_generated_key(request)
    assert {report.name for report in answer.property_reports} == {
        item.value for item in request.requested
    }
    assert {report.name for report in answer.options} == {
        GeneratedKeyOption.START,
        GeneratedKeyOption.INCREMENT,
    }


def test_the_default_type_is_never_rendered(mariadb_dialect):
    class RenderingSpy:
        def to_sql(self, *args, **kwargs):
            raise AssertionError("the suggestion must not render default_type")

    answer = mariadb_dialect.suggest_generated_key(
        GeneratedKeyRequest(default_type=RenderingSpy())
    )
    assert isinstance(answer, GeneratedKeySuggestion)
