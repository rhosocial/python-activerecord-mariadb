# src/rhosocial/activerecord/backend/impl/mariadb/mixins/__init__.py
"""MariaDB dialect-specific Mixin implementations.

This module provides modular mixin classes that implement MariaDB-specific
functionality shared between sync and async backends.

Mixin Organization:
- introspection.py: Database metadata introspection
- transaction.py: Transaction isolation level management
- backend.py: Backend common functionality
- sequence.py: SEQUENCE storage engine support (MariaDB 10.3+)
- returning.py: RETURNING clause support (MariaDB 10.5+)
- system_versioning.py: System-versioned tables (MariaDB 10.3+)
- dml.py: DML operations (INSERT IGNORE, REPLACE, LOAD DATA)
- spatial.py: Spatial data types and functions
- locking.py: Row-level locking (FOR UPDATE, LOCK IN SHARE MODE, SKIP LOCKED)
- index_hint.py: Old-style index hints after a table reference
- trigger.py: Trigger DDL with INSTEAD OF support (MariaDB 10.4+)
- json.py: JSON functions and arrow operators
- set_type.py: SET type support
- fulltext.py: Full-text search support
- cte.py: Common Table Expressions support
- window.py: Window functions support
- datetime.py: DateTime formatting (DATE_ADD/SUB, TIMESTAMPDIFF)
- collation.py: COLLATE expression support
- filter_clause.py: FILTER clause support
- set_operation.py: INTERSECT/EXCEPT support
- upsert.py: ON DUPLICATE KEY UPDATE support
- explain.py: EXPLAIN FORMAT/ANALYZE support
- grouping.py: ROLLUP support
- join.py: LATERAL join support
- array.py: Array support (not natively supported)
- ddl_table.py: the table domain -- CREATE TABLE options plus the RENAME TABLE
  statement and the statement-level ALTER TABLE qualifiers
- ddl_column.py: the column domain -- DDL column capability checks plus the
  MODIFY / CHANGE COLUMN actions and the IF [NOT] EXISTS column qualifiers
- view.py: View DDL support
- generated_column.py: Generated column, identity and auto-increment support
- function.py: SQL function version checks
- namespace.py: which namespace levels a MariaDB name may carry
- column_type.py: the column class each common Python type means here
"""

from .introspection import MariaDBIntrospectionMixin
from .status import MariaDBStatusDialectMixin
from .transaction import MariaDBTransactionMixin
from .backend import (
    CONNECTION_ERROR_CODES,
    MARIADB_VERSION_BOUNDARIES,
    MariaDBBackendMixin,
    driver_error_code,
)
from .sequence import MariaDBSequenceMixin
from .returning import MariaDBReturningMixin
from .ddl_database import MariaDBDatabaseMixin
from .system_versioning import MariaDBSystemVersioningMixin
from .dml import MariaDBDMLOperationMixin
from .spatial import MariaDBSpatialMixin
from .locking import MariaDBLockingMixin
from .index_hint import MariaDBIndexHintMixin
from .trigger import MariaDBTriggerMixin
from .json import MariaDBJSONMixin
from .fulltext_search import MariaDBFullTextSearchMixin
from .ddl_table import (
    MariaDBTableMixin,
    MariaDBRenameTableMixin,
    MariaDBAlterTableMixin,
)
from .set_type import MariaDBSetTypeMixin
from .concurrency import MariaDBConcurrencyMixin, AsyncMariaDBConcurrencyMixin
from .partition import MariaDBPartitionMixin
from .partition_maintenance import MariaDBPartitionMaintenanceMixin
from .types import MariaDBTypeSupportMixin
from .truncate import MariaDBTruncateMixin
from .ddl.constraint import MariaDBAlterConstraintModifierMixin
from .ddl_alter_table_options import MariaDBAlterTableOptionsMixin
from .ddl.maintenance import MariaDBMaintenanceMixin
from .ddl.routine import MariaDBRoutineMixin
from .ddl.admin import MariaDBAdminMixin
# New mixins from dialect.py split
from .datetime import MariaDBDateTimeMixin
from .charset_collation import (
    MariaDBCharset,
    MariaDBCollation,
    MariaDBStorageEngine,
    MariaDBCharsetCollationMixin,
)
from .cte import MariaDBCTEMixin
from .window import MariaDBWindowMixin
from .filter_clause import MariaDBFilterClauseMixin
from .set_operation import MariaDBSetOperationMixin
from .dql import MariaDBDQLMixin
from .upsert import MariaDBUpsertMixin
from .explain import MariaDBExplainMixin
from .grouping import MariaDBGroupingMixin
from .join import MariaDBJoinMixin
from .array import MariaDBArrayMixin
from .string_ops import MariaDBStringOpsMixin
from .trim import MariaDBTrimMixin
from .ddl_column import (
    MariaDBDDLColumnMixin,
    MariaDBModifyColumnMixin,
    MariaDBAlterColumnModifierMixin,
)
from .ddl_view import MariaDBViewMixin
from .generated_column import MariaDBGeneratedColumnMixin
from .function import MariaDBFunctionMixin
from .namespace import MariaDBNamespaceMixin
from .column_type import MariaDBColumnTypeMixin
from .literal import MariaDBLiteralValueMixin

__all__ = [
    'MARIADB_VERSION_BOUNDARIES',
    'MariaDBIntrospectionMixin',
    'MariaDBStatusDialectMixin',
    'MariaDBTransactionMixin',
    'MariaDBBackendMixin',
    'CONNECTION_ERROR_CODES',
    'driver_error_code',
    'MariaDBSequenceMixin',
    'MariaDBReturningMixin',
    'MariaDBSystemVersioningMixin',
    'MariaDBDMLOperationMixin',
    'MariaDBSpatialMixin',
    'MariaDBLockingMixin',
    'MariaDBIndexHintMixin',
    'MariaDBTriggerMixin',
    'MariaDBJSONMixin',
    'MariaDBFullTextSearchMixin',
    'MariaDBTableMixin',
    'MariaDBSetTypeMixin',
    'MariaDBModifyColumnMixin',
    'MariaDBConcurrencyMixin',
    'AsyncMariaDBConcurrencyMixin',
    'MariaDBPartitionMixin',
    'MariaDBPartitionMaintenanceMixin',
    'MariaDBTypeSupportMixin',
    'MariaDBColumnTypeMixin',
    'MariaDBAlterColumnModifierMixin',
    'MariaDBAlterConstraintModifierMixin',
    'MariaDBRenameTableMixin',
    'MariaDBTruncateMixin',
    'MariaDBAlterTableMixin',
    'MariaDBMaintenanceMixin',
    'MariaDBAlterTableOptionsMixin',
    'MariaDBRoutineMixin',
    'MariaDBAdminMixin',
    'MariaDBDateTimeMixin',
    'MariaDBCharset',
    'MariaDBCollation',
    'MariaDBStorageEngine',
    'MariaDBCharsetCollationMixin',
    'MariaDBDatabaseMixin',
    'MariaDBCTEMixin',
    'MariaDBWindowMixin',
    'MariaDBFilterClauseMixin',
    'MariaDBSetOperationMixin',
    'MariaDBDQLMixin',
    'MariaDBUpsertMixin',
    'MariaDBExplainMixin',
    'MariaDBGroupingMixin',
    'MariaDBJoinMixin',
    'MariaDBArrayMixin',
    'MariaDBStringOpsMixin',
    'MariaDBTrimMixin',
    'MariaDBDDLColumnMixin',
    'MariaDBViewMixin',
    'MariaDBGeneratedColumnMixin',
    'MariaDBFunctionMixin',
    'MariaDBNamespaceMixin',
    'MariaDBLiteralValueMixin',
]
