# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/functions/test_functions.py
"""
Tests for MariaDB-specific SQL function factories.

Tests suggest_functions() and the function factories.
"""

import pytest
from rhosocial.activerecord.backend.suggestion.definitions import FunctionSuggestion
from rhosocial.activerecord.backend.suggestion.definitions.state import SuggestionValueState

from rhosocial.activerecord.backend.impl.mariadb import functions
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


class TestFunctionsModule:
    """Test the functions module structure."""

    def test_functions_module_imports(self):
        """Test that functions module can be imported."""
        assert functions is not None
        assert hasattr(functions, "__all__")

    def test_functions_all_contains_expected(self):
        """Test that __all__ contains expected function names."""
        expected = [
            "json_extract",
            "json_unquote",
            "json_object",
            "json_array",
            "json_contains",
            "json_set",
            "json_remove",
            "json_type",
            "json_valid",
            "json_search",
            "st_geom_from_text",
            "st_geom_from_wkb",
            "st_as_text",
            "st_as_geojson",
            "st_distance",
            "st_within",
            "st_contains",
            "st_intersects",
            "match_against",
            "find_in_set",
            "elt",
            "field",
            "round_",
            "pow",
            "power",
            "sqrt",
            "mod",
            "ceil",
            "floor",
            "trunc",
            "max_",
            "min_",
            "avg",
            "bit_and",
            "bit_or",
            "bit_xor",
            "bit_count",
            "bit_get_bit",
            "bit_shift_left",
            "bit_shift_right",
        ]
        for func in expected:
            assert func in functions.__all__, f"Missing function: {func}"

    def test_functions_count(self):
        """Test total number of functions."""
        assert len(functions.__all__) == 40


class TestSupportsFunctions:
    """Test the suggest_functions() method."""

    def test_suggest_functions_returns_catalogue(self):
        """Test that suggest_functions returns the frozen suggestion value."""
        dialect = MariaDBDialect(version=(10, 6, 0))
        suggestion = dialect.suggest_functions()
        assert isinstance(suggestion, FunctionSuggestion)
        assert isinstance(suggestion.functions, frozenset)
        assert suggestion.state is SuggestionValueState.VALUED
        assert len(suggestion.functions) > 0

    def test_suggest_functions_all_names_are_strings(self):
        """Test that the catalogue holds only supported names, no flags."""
        dialect = MariaDBDialect(version=(10, 6, 0))
        result = dialect.suggest_functions().functions
        for name in result:
            assert isinstance(name, str), f"Non-string catalogue entry: {name!r}"

    def test_suggest_functions_json_functions(self):
        """Test JSON functions are supported on modern MariaDB."""
        dialect = MariaDBDialect(version=(10, 6, 0))
        result = dialect.suggest_functions().functions
        json_funcs = ["json_extract", "json_type", "json_valid", "json_search"]
        for func in json_funcs:
            assert func in result, f"{func} should be supported"

    def test_suggest_functions_spatial_functions(self):
        """Test spatial functions are supported on modern MariaDB."""
        dialect = MariaDBDialect(version=(10, 2, 0))
        result = dialect.suggest_functions().functions
        spatial_funcs = ["st_geom_from_text", "st_distance", "st_contains"]
        for func in spatial_funcs:
            assert func in result, f"{func} should be supported on 10.2+"

    def test_suggest_functions_old_version(self):
        """Test functions are not supported on old MariaDB versions."""
        dialect_old = MariaDBDialect(version=(10, 1, 0))
        result_old = dialect_old.suggest_functions().functions

        dialect_new = MariaDBDialect(version=(10, 6, 0))
        result_new = dialect_new.suggest_functions().functions

        assert "json_extract" not in result_old
        assert "json_extract" in result_new

    def test_suggest_functions_version_boundaries(self):
        """Test version boundary checks."""
        dialect_10_2_3 = MariaDBDialect(version=(10, 2, 3))
        dialect_10_2_2 = MariaDBDialect(version=(10, 2, 2))

        result_10_2_3 = dialect_10_2_3.suggest_functions().functions
        result_10_2_2 = dialect_10_2_2.suggest_functions().functions

        assert "json_extract" in result_10_2_3
        assert "json_extract" not in result_10_2_2

    def test_suggest_functions_math_functions(self):
        """Test math functions are available on all versions.

        TRUNC is not among them. It is absent from 10.2 through 12.1 and
        present from 12.2, measured against the scenario servers, so the
        registry gates it. The rest have been in MariaDB for longer than the
        oldest version this backend supports.
        """
        dialect = MariaDBDialect(version=(10, 0, 0))
        result = dialect.suggest_functions().functions
        math_funcs = ["round_", "pow", "sqrt", "ceil", "floor"]
        for func in math_funcs:
            assert func in result, f"{func} should be supported"
        assert "trunc" not in result


class TestFunctionFactories:
    """Test individual function factories."""

    @pytest.fixture
    def dialect(self):
        """Create a dialect instance for testing."""
        return MariaDBDialect(version=(10, 6, 0))

    def test_json_extract(self, dialect):
        """Test json_extract factory."""
        result = functions.json_extract(dialect, "column", "$.name")
        assert result is not None

    def test_json_type(self, dialect):
        """Test json_type factory."""
        result = functions.json_type(dialect, "column")
        assert result is not None

    def test_json_valid(self, dialect):
        """Test json_valid factory."""
        result = functions.json_valid(dialect, "column")
        assert result is not None

    def test_json_search(self, dialect):
        """Test json_search factory."""
        result = functions.json_search(dialect, "column", "search")
        assert result is not None

    def test_st_geom_from_text(self, dialect):
        """Test st_geom_from_text factory."""
        result = functions.st_geom_from_text(dialect, "POINT(0 0)")
        assert result is not None

    def test_st_distance(self, dialect):
        """Test st_distance factory."""
        result = functions.st_distance(dialect, "geom1", "geom2")
        assert result is not None

    def test_round_(self, dialect):
        """Test round_ factory: a classed node for a declared operand.

        The classed RoundFunction normalises its operands: a bare number
        becomes a value node, and a column has to be a Column, because a
        bare string was never a readable way to name one (the parse that
        used to guess was removed from this module long before).
        """
        from rhosocial.activerecord.backend.expression import Column

        result = functions.round_(dialect, Column(dialect, "value"))
        assert result is not None

    def test_pow(self, dialect):
        """Test pow factory."""
        result = functions.pow(dialect, 2, 3)
        assert result is not None

    def test_bit_and(self, dialect):
        """Test bit_and factory."""
        result = functions.bit_and(dialect, 1, 2)
        assert result is not None

    def test_bit_count(self, dialect):
        """Test bit_count factory."""
        result = functions.bit_count(dialect, 5)
        assert result is not None

    def test_find_in_set(self, dialect):
        """Test find_in_set factory."""
        result = functions.find_in_set(dialect, "value", "column")
        assert result is not None

    def test_elt(self, dialect):
        """Test elt factory."""
        result = functions.elt(dialect, 1, "a", "b", "c")
        assert result is not None

    def test_field(self, dialect):
        """Test field factory."""
        result = functions.field(dialect, "b", "a", "b", "c")
        assert result is not None

    def test_match_against(self, dialect):
        """Test match_against factory returns expression object."""
        result = functions.match_against(dialect, "content", "search")
        assert result is not None
        assert hasattr(result, "__class__")


class TestCharLengthSpelling:
    """The character-length entry point spells CHAR_LENGTH here.

    The base's LENGTH answers a different question on MariaDB: measured on
    13.1.1 (scenario ``mariadb_131rc``), ``LENGTH('héllo')`` is 6 (bytes, é being
    two of them) while ``CHAR_LENGTH('héllo')`` is 5 (characters), so the
    override is what keeps the node's character-unit semantic honest.
    """

    def test_char_length_spells_char_length(self, mariadb_dialect):
        from rhosocial.activerecord.backend.expression import Column
        from rhosocial.activerecord.backend.expression.functions.string import (
            CharLengthFunction,
        )

        sql, params = CharLengthFunction(mariadb_dialect, Column(mariadb_dialect, "name")).to_sql()
        assert sql == "CHAR_LENGTH(`name`)"
        assert params == ()

    def test_char_length_unit_stays_out_of_the_sql(self, mariadb_dialect):
        from rhosocial.activerecord.backend.expression import Column
        from rhosocial.activerecord.backend.expression.functions.string import (
            CharLengthFunction,
        )

        # The unit records the semantics the caller asked for and neither
        # the base nor this override renders it: the kind's one spelling
        # here is the character-length one. A caller who wants octets or
        # bits is served by the dedicated OctetLengthFunction /
        # BitLengthFunction nodes, which carry their own spellings.
        for unit in ("char", "octet", "bit"):
            sql, _ = CharLengthFunction(
                mariadb_dialect, Column(mariadb_dialect, "name"), unit
            ).to_sql()
            assert sql == "CHAR_LENGTH(`name`)"
