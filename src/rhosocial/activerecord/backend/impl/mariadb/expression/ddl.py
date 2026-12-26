# src/rhosocial/activerecord/backend/impl/mariadb/expression/ddl.py
"""MariaDB migration-facing DDL surface.

Re-exports base DDL statements/actions and MariaDB-specific DDL statements.
Import migration DDL from this module so migrations stay bound to the MariaDB
backend's own expression namespace (MariaDB diverges from MySQL).
"""

from rhosocial.activerecord.backend.expression.statements.ddl_table import (
    CreateTableStatement,
    DropTableStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_alter import (
    AlterTableStatement,
    AlterTableAction,
    AlterTableActionType,
    AddColumnAction,
    DropColumnAction,
    AlterColumnAction,
    AddTableConstraintAction,
    DropTableConstraintAction,
    AlterConstraintAction,
    RenameTableAction,
    RenameColumnAction,
    AddIndexAction,
    DropIndexAction,
    ModifyColumnAction,
    ChangeColumnAction,
    ColumnAlterOperation,
)
from rhosocial.activerecord.backend.expression.statements.ddl_index import (
    CreateIndexStatement,
    DropIndexStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_view import (
    CreateViewStatement,
    DropViewStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_schema import (
    CreateSchemaStatement,
    DropSchemaStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_trigger import (
    CreateTriggerStatement,
    DropTriggerStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_function import (
    CreateFunctionStatement,
    DropFunctionStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_sequence import (
    CreateSequenceStatement,
    DropSequenceStatement,
    AlterSequenceStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_database import (
    CreateDatabaseStatement,
    DropDatabaseStatement,
    AlterDatabaseStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_truncate import (
    TruncateStatement,
)

from .statements.alter_table import MariaDBAlterTableExpression
from .statements.alter_table_options import MariaDBAlterTableOptionsStatement
from .statements.alter_table_specs import MariaDBAlterTableAlgorithmLockStatement
from .statements.rename_table import MariaDBRenameTableStatement
from .statements.rename_index import MariaDBRenameIndexStatement
from .statements.truncate import MariaDBTruncateExpression
from .statements.table_options import MariaDBCreateTableOptions
from .statements.system_versioning_ddl import MariaDBAlterTableSystemVersioningStatement
from .statements.routine import (
    MariaDBCreateFunctionStatement,
    MariaDBCreateProcedureStatement,
    MariaDBDropFunctionStatement,
    MariaDBDropProcedureStatement,
)
from .query_parts.partition import (
    MariaDBPartitionClause,
    MariaDBPartitionByRange,
    MariaDBPartitionByRangeColumns,
    MariaDBPartitionByList,
    MariaDBPartitionByListColumns,
    MariaDBPartitionByHash,
    MariaDBPartitionByKey,
)
from .operators.partition import (
    MariaDBPartitionTableExpression,
    MariaDBAddPartitionExpression,
    MariaDBDropPartitionExpression,
    MariaDBTruncatePartitionExpression,
    MariaDBReorganizePartitionExpression,
    MariaDBRemovePartitioningExpression,
    MariaDBCoalescePartitionExpression,
    MariaDBExchangePartitionStatement,
)

__all__ = [
    "CreateTableStatement",
    "DropTableStatement",
    "TruncateStatement",
    "AlterTableStatement",
    "AlterTableAction",
    "AlterTableActionType",
    "AddColumnAction",
    "DropColumnAction",
    "AlterColumnAction",
    "AddTableConstraintAction",
    "DropTableConstraintAction",
    "AlterConstraintAction",
    "RenameTableAction",
    "RenameColumnAction",
    "AddIndexAction",
    "DropIndexAction",
    "ModifyColumnAction",
    "ChangeColumnAction",
    "ColumnAlterOperation",
    "CreateIndexStatement",
    "DropIndexStatement",
    "CreateViewStatement",
    "DropViewStatement",
    "CreateSchemaStatement",
    "DropSchemaStatement",
    "CreateTriggerStatement",
    "DropTriggerStatement",
    "CreateFunctionStatement",
    "DropFunctionStatement",
    "CreateSequenceStatement",
    "DropSequenceStatement",
    "AlterSequenceStatement",
    "CreateDatabaseStatement",
    "DropDatabaseStatement",
    "AlterDatabaseStatement",
    "MariaDBAlterTableExpression",
    "MariaDBAlterTableOptionsStatement",
    "MariaDBAlterTableAlgorithmLockStatement",
    "MariaDBRenameTableStatement",
    "MariaDBRenameIndexStatement",
    "MariaDBTruncateExpression",
    "MariaDBCreateTableOptions",
    "MariaDBAlterTableSystemVersioningStatement",
    "MariaDBCreateFunctionStatement",
    "MariaDBCreateProcedureStatement",
    "MariaDBDropFunctionStatement",
    "MariaDBDropProcedureStatement",
    "MariaDBPartitionClause",
    "MariaDBPartitionByRange",
    "MariaDBPartitionByRangeColumns",
    "MariaDBPartitionByList",
    "MariaDBPartitionByListColumns",
    "MariaDBPartitionByHash",
    "MariaDBPartitionByKey",
    "MariaDBPartitionTableExpression",
    "MariaDBAddPartitionExpression",
    "MariaDBDropPartitionExpression",
    "MariaDBTruncatePartitionExpression",
    "MariaDBReorganizePartitionExpression",
    "MariaDBRemovePartitioningExpression",
    "MariaDBCoalescePartitionExpression",
    "MariaDBExchangePartitionStatement",
]

