# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/ddl/test_alter_column_spelling.py
"""The shared ``AlterColumnAction`` node versus MariaDB's own spelling.

MariaDB changes a column's type with ``MODIFY COLUMN`` and the complete column
definition; the SQL-standard ``ALTER COLUMN ... SET DATA TYPE`` is not its
grammar (measured on 13.0: syntax error near ``DATA TYPE``). The shared node
carries only the new type, so MariaDB's formatter refuses it rather than losing
nullability and defaults. ``supports_alter_column_type`` answers False for that
node; the alter-table suggestion reaches the feature through
``ModifyColumnAction``.

Defaults are different: MariaDB does accept ``ALTER COLUMN c SET DEFAULT`` /
``DROP DEFAULT`` (measured on 13.0), so that probe answers True.
"""

import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    AlterColumnAction,
    AlterTableStatement,
    ColumnAlterOperation,
    ColumnDefinition,
    DropColumnAction,
    ModifyColumnAction,
)
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def test_standard_type_change_is_refused():
    dialect = MariaDBDialect()
    action = AlterColumnAction(
        dialect,
        "c",
        ColumnAlterOperation.SET_DATA_TYPE,
        new_value=IntegerType(dialect),
    )
    with pytest.raises(UnsupportedFeatureError):
        AlterTableStatement(dialect, Table(dialect, "t"), action).to_sql()


def test_modify_column_is_the_type_change_spelling():
    dialect = MariaDBDialect()
    action = ModifyColumnAction(dialect, ColumnDefinition(dialect, "c", IntegerType(dialect)))
    sql, _ = AlterTableStatement(dialect, Table(dialect, "t"), action).to_sql()
    assert sql == "ALTER TABLE `t` MODIFY COLUMN `c` INT"


def test_statement_join_keeps_one_space():
    """The action part joins with one space, not a leading space plus another."""
    dialect = MariaDBDialect()
    action = DropColumnAction(dialect, "c")
    sql, _ = AlterTableStatement(dialect, Table(dialect, "t"), action).to_sql()
    assert sql == "ALTER TABLE `t` DROP COLUMN `c`"


def test_capability_probes_name_the_spellings():
    dialect = MariaDBDialect()
    assert dialect.supports_alter_column_type() is False
    assert dialect.supports_alter_column_default() is True
    assert dialect.supports_modify_column() is True


def test_set_default_is_rendered():
    dialect = MariaDBDialect()
    action = AlterColumnAction(
        dialect, "c", ColumnAlterOperation.SET_DEFAULT, new_value=7
    )
    sql, _ = AlterTableStatement(dialect, Table(dialect, "t"), action).to_sql()
    assert sql == "ALTER TABLE `t` ALTER COLUMN `c` SET DEFAULT 7"
