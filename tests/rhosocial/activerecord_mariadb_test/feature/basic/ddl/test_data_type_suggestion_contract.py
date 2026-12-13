# tests/activerecord_mariadb_test/feature/basic/ddl/test_data_type_suggestion_contract.py
"""Thin bridge that runs the shared suggested-data-type contract here."""

import pytest
from rhosocial.activerecord.backend.suggestion import (
    ColumnTypeSuggestion,
    DataAdapterSuggestion,
    DataTypeSuggestion,
    SpecificColumnTypeSuggestion,
    SpecificDataTypeSuggestion,
    SubstituteTypeSuggestion,
)
from rhosocial.activerecord.testsuite.feature.backend.suggestion.data_types.test_data_type_suggestion_contract import *  # noqa: F403

#: One value per collection suggestion, with a listed and an unlisted member.
_SUGGESTION_VALUES = (
    (ColumnTypeSuggestion, {"table": {int: object}}, int, str, "column-type"),
    (SpecificColumnTypeSuggestion, {"table": {int: object}}, int, str, "specific-column-type"),
    (DataTypeSuggestion, {"table": {int: object}}, int, str, "data-type"),
    (SpecificDataTypeSuggestion, {"table": {int: object}}, int, str, "specific-data-type"),
    (SubstituteTypeSuggestion, {"mapping": {"json": dict}}, "json", "array", "substitute"),
    (DataAdapterSuggestion, {"table": {int: (object, int)}}, int, str, "data-adapter"),
)


@pytest.mark.parametrize(
    "definition, payload, listed, unlisted",
    [entry[:-1] for entry in _SUGGESTION_VALUES],
    ids=[entry[-1] for entry in _SUGGESTION_VALUES],
)
def test_a_published_table_distinguishes_listed_from_unlisted(
    definition, payload, listed, unlisted
):
    """A normal table answers listed for a member and unlisted for an absence."""
    suggestion = definition(**payload)

    assert suggestion.published is True
    assert suggestion.verdict(listed) == "listed"
    assert suggestion.verdict(unlisted) == "unlisted"


@pytest.mark.parametrize(
    "definition, payload, listed, unlisted",
    [entry[:-1] for entry in _SUGGESTION_VALUES],
    ids=[entry[-1] for entry in _SUGGESTION_VALUES],
)
def test_an_unpublished_table_reports_unpublished(definition, payload, listed, unlisted):
    """``published=False`` is a third verdict, not a larger list of absences."""
    suggestion = definition(**payload, published=False)

    assert suggestion.published is False
    assert suggestion.verdict(listed) == "unpublished"
    assert suggestion.verdict(unlisted) == "unpublished"
