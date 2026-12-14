# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/dialect/test_string_concatenation_suggestion.py
"""MariaDB concatenates with ``CONCAT``; ``||`` is logical OR.

The operator is only concatenation under the ``PIPES_AS_CONCAT`` SQL mode, a
session setting rather than a capability, so a strict request for it is refused
with the function as the alternative and a lenient one is downgraded with an
``honoured=False`` report.
"""

from rhosocial.activerecord.backend.suggestion import (
    ConcatenationMechanism,
    ConcatenationProperty,
    StringConcatenationRequest,
    SuggestionAnswerStatus,
)


def test_the_default_mechanism_is_the_function(mariadb_dialect):
    answer = mariadb_dialect.suggest_string_concatenation()
    assert answer.mechanism is ConcatenationMechanism.FUNCTION
    assert answer.function == "CONCAT"


def test_the_operator_is_refused_when_strict(mariadb_dialect):
    answer = mariadb_dialect.suggest_string_concatenation(
        StringConcatenationRequest(
            preferred=ConcatenationMechanism.OPERATOR, strict=True
        )
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.alternatives == (ConcatenationMechanism.FUNCTION,)
    assert answer.reason


def test_a_lenient_operator_request_is_downgraded_with_a_report(mariadb_dialect):
    answer = mariadb_dialect.suggest_string_concatenation(
        StringConcatenationRequest(
            preferred=ConcatenationMechanism.OPERATOR,
            strict=False,
            requested=(ConcatenationProperty.MECHANISM,),
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.mechanism is None
    report = {item.name: item for item in answer.property_reports}[
        ConcatenationProperty.MECHANISM.value
    ]
    assert report.honoured is False
