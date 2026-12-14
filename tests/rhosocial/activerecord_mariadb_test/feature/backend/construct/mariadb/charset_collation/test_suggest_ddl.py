# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/mariadb/charset_collation/test_suggest_ddl.py
"""The dialect's engine/charset suggestions are real CREATE TABLE input.

``suggest_storage_engine()`` and ``suggest_text_encoding()`` are not decorative
answers kept for protocol conformance: their values are the exact spellings
``MariaDBCreateTableOptions`` accepts, so a caller can feed them straight into
the table options and get renderable DDL. This pins that contract without a
server, by constructing the options and rendering the ``CREATE TABLE``.
"""

from rhosocial.activerecord.backend.expression import CreateTableStatement
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import IntegerType

from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.impl.mariadb.expression import (
    MariaDBCreateTableOptions,
)


def _options_from_suggestions(dialect):
    """Build the MariaDB table options from the two suggestions, as a user would."""
    engine = dialect.suggest_storage_engine().selected
    encoding = dialect.suggest_text_encoding().selected
    return MariaDBCreateTableOptions(
        dialect,
        engine=engine.engine,
        charset=encoding.charset,
        collate=encoding.collation,
    )


def test_suggested_values_pass_the_dialect_validators():
    """The suggestions already validate; re-validate to pin the round trip."""
    dialect = MariaDBDialect(version=(10, 6, 0))
    engine = dialect.suggest_storage_engine().selected
    encoding = dialect.suggest_text_encoding().selected

    assert dialect.validate_storage_engine_name(engine.engine) == engine.engine
    assert dialect.validate_charset_name(encoding.charset) == encoding.charset
    assert dialect.validate_collation_by_name(encoding.collation) == encoding.collation


def test_suggested_values_populate_the_typed_options():
    dialect = MariaDBDialect(version=(10, 6, 0))
    options = _options_from_suggestions(dialect)

    assert options.engine == dialect.suggest_storage_engine().selected.engine == "InnoDB"
    assert options.charset == dialect.suggest_text_encoding().selected.charset == "utf8mb4"
    assert options.collate == "utf8mb4_general_ci"


def test_recommended_classmethod_matches_the_explicit_construction():
    dialect = MariaDBDialect(version=(10, 6, 0))

    seeded = MariaDBCreateTableOptions.recommended(dialect)
    explicit = _options_from_suggestions(dialect)

    assert (seeded.engine, seeded.charset, seeded.collate) == (
        "InnoDB",
        "utf8mb4",
        "utf8mb4_general_ci",
    )
    assert (seeded.engine, seeded.charset, seeded.collate) == (
        explicit.engine,
        explicit.charset,
        explicit.collate,
    )


def test_recommended_classmethod_allows_overriding_one_suggestion():
    """Other keywords still reach the constructor, so the seed is a default only."""
    dialect = MariaDBDialect(version=(10, 6, 0))
    options = MariaDBCreateTableOptions.recommended(dialect, engine="Aria", auto_increment=1)

    assert options.engine == "Aria"
    assert options.charset == "utf8mb4"
    assert options.auto_increment == 1


def test_default_constructor_still_has_no_seeded_values():
    """``recommended()`` is additive: the plain constructor stays explicit."""
    dialect = MariaDBDialect(version=(10, 6, 0))
    options = MariaDBCreateTableOptions(dialect)

    assert options.engine is None
    assert options.charset is None
    assert options.collate is None


def test_suggestions_render_into_create_table_sql():
    dialect = MariaDBDialect(version=(10, 6, 0))
    expr = CreateTableStatement(
        dialect,
        table=Table(dialect, "t"),
        columns=[ColumnDefinition(dialect, "id", IntegerType(dialect))],
        table_options=_options_from_suggestions(dialect),
    )

    sql, params = expr.to_sql()

    assert "ENGINE='InnoDB'" in sql
    assert "DEFAULT CHARSET='utf8mb4'" in sql
    assert "COLLATE='utf8mb4_general_ci'" in sql
    assert params == ()


def test_recommended_options_render_into_create_table_sql():
    dialect = MariaDBDialect(version=(10, 6, 0))
    expr = CreateTableStatement(
        dialect,
        table=Table(dialect, "t"),
        columns=[ColumnDefinition(dialect, "id", IntegerType(dialect))],
        table_options=MariaDBCreateTableOptions.recommended(dialect),
    )

    sql, params = expr.to_sql()

    assert sql.startswith("CREATE TABLE `t`")
    assert "ENGINE='InnoDB'" in sql
    assert "DEFAULT CHARSET='utf8mb4'" in sql
    assert "COLLATE='utf8mb4_general_ci'" in sql
    assert params == ()
