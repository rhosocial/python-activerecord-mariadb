# src/rhosocial/activerecord/backend/impl/mariadb/protocols/__init__.py
"""MariaDB dialect-specific protocol definitions.

This module provides modular protocol classes for features specific to MariaDB,
covering both features shared with MySQL and MariaDB-exclusive features.

MariaDB version mapping (relative to MySQL):
  - MySQL 5.6+ → MariaDB 10.0+
  - MySQL 5.7+ → MariaDB 10.2+
  - MySQL 8.0+ → MariaDB 10.3+
  - MySQL 8.4+ → MariaDB 11.0+

Protocol Organization:
- dml.py: DML operations (INSERT IGNORE, REPLACE, LOAD DATA)
- ddl_table.py: the table domain (CREATE TABLE, RENAME TABLE, ALTER TABLE
  statement-level qualifiers)
- trigger.py: Trigger DDL protocol
- set_type.py: SET type support
- json.py: JSON function support
- spatial.py: Spatial data types and functions
- fulltext_search.py: Full-text search support
- locking.py: Row-level locking (FOR UPDATE, LOCK IN SHARE MODE, SKIP LOCKED)
- index_hint.py: Old-style index hints on a table reference
- ddl_column.py: MODIFY/CHANGE COLUMN support
- sequence.py: SEQUENCE storage engine support (MariaDB 10.3+)
- returning.py: RETURNING clause support (MariaDB 10.5+)
- set_operation.py: INTERSECT/EXCEPT set operations
- system_versioning.py: System-versioned tables (MariaDB 10.3+)
- window.py: Window functions support
- cte.py: Common Table Expressions support
- partition.py: Table partitioning support
- types.py: Native MariaDB data types and the attributes they carry
"""

from .charset_collation import MariaDBCharsetCollationSupport
from .server_parameters import MariaDBServerParametersSupport
from .cte import MariaDBCTESupport
from .dml import MariaDBDMLOperationSupport
from .fulltext_search import MariaDBFullTextSearchSupport
from .json import MariaDBJSONFunctionSupport
from .locking import MariaDBLockingSupport
from .index_hint import MariaDBIndexHintSupport
from .ddl_column import MariaDBModifyColumnSupport
from .partition import MariaDBPartitionSupport
from .returning import MariaDBReturningSupport
from .sequence import MariaDBSequenceSupport
from .set_operation import MariaDBIntersectExceptSupport
from .set_type import MariaDBSetTypeSupport
from .spatial import MariaDBSpatialSupport
from .system_versioning import MariaDBSystemVersioningSupport
from .ddl_table import (
    MariaDBTableSupport,
    MariaDBRenameTableSupport,
    MariaDBAlterTableSupport,
)
from .trigger import MariaDBTriggerSupport
from .window import MariaDBWindowFunctionSupport
from .maintenance import MariaDBMaintenanceSupport
from .routine import MariaDBRoutineSupport
from .admin import MariaDBAdminSupport
from .types import MariaDBTypeSupport

__all__ = [
    'MariaDBDMLOperationSupport',
    'MariaDBTriggerSupport',
    'MariaDBTableSupport',
    'MariaDBSetTypeSupport',
    'MariaDBJSONFunctionSupport',
    'MariaDBSpatialSupport',
    'MariaDBFullTextSearchSupport',
    'MariaDBLockingSupport',
    'MariaDBIndexHintSupport',
    'MariaDBModifyColumnSupport',
    'MariaDBSequenceSupport',
    'MariaDBReturningSupport',
    'MariaDBIntersectExceptSupport',
    'MariaDBSystemVersioningSupport',
    'MariaDBWindowFunctionSupport',
    'MariaDBCTESupport',
    'MariaDBCharsetCollationSupport',
    'MariaDBPartitionSupport',
    'MariaDBRenameTableSupport',
    'MariaDBAlterTableSupport',
    'MariaDBMaintenanceSupport',
    'MariaDBRoutineSupport',
    'MariaDBAdminSupport',
    'MariaDBTypeSupport',
    'MariaDBServerParametersSupport',
]
