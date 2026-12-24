# src/rhosocial/activerecord/backend/impl/mariadb/explain/__init__.py
"""MariaDB EXPLAIN result types module.

MariaDB 10.6+ supports EXPLAIN FORMAT=JSON/TRADITIONAL and
ANALYZE FORMAT=JSON/TRADITIONAL.

``IndexUsage`` is the shared cross-backend index-usage vocabulary defined by
:mod:`rhosocial.activerecord.backend.explain.usage`; it is re-exported here
for callers that import backend-specific EXPLAIN symbols from one module.
"""

from rhosocial.activerecord.backend.explain import IndexUsage

from .types import (
    MariaDBExplainRow,
    MariaDBExplainResult,
    MariaDBExplainJsonResult,
    MariaDBExplainAnalyzeResult,
)

__all__ = [
    "IndexUsage",
    "MariaDBExplainRow",
    "MariaDBExplainResult",
    "MariaDBExplainJsonResult",
    "MariaDBExplainAnalyzeResult",
]
