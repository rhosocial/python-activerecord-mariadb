# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/mariadb/ddl_improvements/test_mariadb_ddl_improvements.py
"""Tests for MariaDB DDL improvements: capability gating, UnsupportedFeatureError."""
import pytest

from rhosocial.activerecord.model import ActiveRecord
from rhosocial.activerecord.backend.expression import (
    ColumnDefinition,
    CreateTableStatement,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError


class TestMariaDBViewCapabilityGating:
    """Tests for MariaDB VIEW DDL capability gating."""

    def test_or_replace_view_supported(self):
        """MariaDB supports CREATE OR REPLACE VIEW."""
        dialect = MariaDBDialect()
        assert dialect.supports_or_replace_view() is True

    def test_drop_view_if_exists_supported(self):
        """MariaDB supports DROP VIEW IF EXISTS."""
        dialect = MariaDBDialect()
        assert dialect.supports_if_exists_view() is True

    def test_create_or_replace_view_supported(self):
        """MariaDB supports the CREATE OR REPLACE VIEW spelling."""
        dialect = MariaDBDialect()
        assert dialect.supports_create_or_replace_view() is True

    def test_cascade_view_supported(self):
        """MariaDB supports DROP VIEW CASCADE."""
        dialect = MariaDBDialect()
        assert dialect.supports_cascade_view() is True

    def test_materialized_view_not_supported(self):
        """MariaDB does not support materialized views."""
        dialect = MariaDBDialect()
        assert dialect.supports_materialized_view() is False


class TestMariaDBColumnCapabilityGating:
    """Tests for MariaDB COLUMN DDL capability gating."""

    def test_foreign_key_on_delete_supported(self):
        """MariaDB supports FK ON DELETE."""
        dialect = MariaDBDialect()
        assert dialect.supports_foreign_key_on_delete() is True

    def test_foreign_key_on_update_supported(self):
        """MariaDB supports FK ON UPDATE."""
        dialect = MariaDBDialect()
        assert dialect.supports_foreign_key_on_update() is True

    def test_fk_match_not_supported(self):
        """MariaDB does not support FK MATCH."""
        dialect = MariaDBDialect()
        assert dialect.supports_fk_match() is False


class TestMariaDBTriggerCapabilityGating:
    """Tests for MariaDB TRIGGER DDL capability gating."""

    def test_trigger_referencing_not_supported(self):
        """MariaDB does not support trigger REFERENCING clause."""
        dialect = MariaDBDialect()
        assert dialect.supports_trigger_referencing() is False

    def test_trigger_when_not_supported(self):
        """MariaDB does not support trigger WHEN clause."""
        dialect = MariaDBDialect()
        assert dialect.supports_trigger_when() is False


class TestMariaDBFunctionCapabilityGating:
    """Tests for MariaDB FUNCTION DDL capability gating."""

    def test_stored_function_supported(self):
        """MariaDB supports stored functions."""
        dialect = MariaDBDialect()
        assert dialect.supports_stored_function() is True


class InheritedTable(ActiveRecord):
    @classmethod
    def table_name(cls):
        return "inherited"

    id: int

    @classmethod
    def table_inherits(cls):
        return ["parent_a", "parent_b"]


class TablespacedTable(ActiveRecord):
    @classmethod
    def table_name(cls):
        return "tablespaced"

    id: int

    @classmethod
    def table_tablespace(cls):
        return "ts_data"


class TestMariaDBTableDeclarationGating:
    def test_table_declaration_defaults_are_absent(self):
        class Plain(ActiveRecord):
            @classmethod
            def table_name(cls):
                return "plain_table_defaults"

            id: int

        dialect = MariaDBDialect()
        expression = CreateTableStatement(
            dialect,
            Table(dialect, Plain.table_name()),
            columns=[ColumnDefinition(dialect, "id", IntegerType(dialect))],
            inherits=[Table(dialect, name) for name in (Plain.table_inherits() or [])],
            tablespace=Plain.table_tablespace(),
        )
        assert expression.inherits == []
        assert expression.tablespace is None

    def test_table_inherits_is_propagated_and_rejected(self):
        dialect = MariaDBDialect(version=(10, 6, 0))
        assert dialect.supports_table_inheritance() is False
        expression = CreateTableStatement(
            dialect,
            Table(dialect, InheritedTable.table_name()),
            columns=[ColumnDefinition(dialect, "id", IntegerType(dialect))],
            inherits=[Table(dialect, name) for name in (InheritedTable.table_inherits() or [])],
            tablespace=InheritedTable.table_tablespace(),
        )
        assert [parent.name for parent in expression.inherits] == ["parent_a", "parent_b"]
        with pytest.raises(UnsupportedFeatureError, match="INHERITS"):
            expression.to_sql()

    def test_table_tablespace_is_propagated_and_rejected(self):
        dialect = MariaDBDialect(version=(10, 6, 0))
        assert dialect.supports_table_tablespace() is False
        expression = CreateTableStatement(
            dialect,
            Table(dialect, TablespacedTable.table_name()),
            columns=[ColumnDefinition(dialect, "id", IntegerType(dialect))],
            inherits=[Table(dialect, name) for name in (TablespacedTable.table_inherits() or [])],
            tablespace=TablespacedTable.table_tablespace(),
        )
        assert expression.tablespace == "ts_data"
        with pytest.raises(UnsupportedFeatureError, match="TABLESPACE"):
            expression.to_sql()
