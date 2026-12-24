# src/rhosocial/activerecord/backend/impl/mariadb/explain/__init__.py
"""MariaDB EXPLAIN result types module.

MariaDB 10.6+ supports EXPLAIN FORMAT=JSON/TRADITIONAL and
ANALYZE FORMAT=JSON/TRADITIONAL.

``FORMAT=JSON`` and the plain text form of ``ANALYZE`` answer one text cell
holding the whole plan; the backend keeps that text raw and reports its shape
through :data:`MariaDBExplainPlanFormat` instead of parsing it.

``IndexUsage`` is the shared cross-backend index-usage vocabulary defined by
:mod:`rhosocial.activerecord.backend.explain.usage`; it is re-exported here
for callers that import backend-specific EXPLAIN symbols from one module.
"""

from rhosocial.activerecord.backend.explain import IndexUsage

from .types import (
    MariaDBExplainPlanFormat,
    MariaDBExplainRow,
    MariaDBExplainResult,
    MariaDBExplainJsonResult,
    MariaDBExplainAnalyzeResult,
)

__all__ = [
    "IndexUsage",
    "MariaDBExplainPlanFormat",
    "MariaDBExplainRow",
    "MariaDBExplainResult",
    "MariaDBExplainJsonResult",
    "MariaDBExplainAnalyzeResult",
]
