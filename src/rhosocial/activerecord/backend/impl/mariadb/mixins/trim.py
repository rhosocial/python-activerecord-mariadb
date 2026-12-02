# src/rhosocial/activerecord/backend/impl/mariadb/mixins/trim.py
"""MariaDB TRIM formatting.

MariaDB parses the standard ``TRIM([BOTH|LEADING|TRAILING] [chars] FROM expr)``
form natively, so the body delegates to the shared formatter. The method is
declared here so ''generic:trim'' is not left partially composed.
"""
from typing import Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.functions.advanced_functions import (
        TrimExpression,
    )


class MariaDBTrimMixin:
    """TRIM formatter, resolved to MariaDB."""

    # A pure formatter: the node's spelling is the answer, so no gate.
    __capability_gate__ = False

    def format_trim_expression(self, expr: "TrimExpression") -> Tuple[str, Tuple]:
        """Render a ``TRIM`` node through the shared formatter."""
        return super().format_trim_expression(expr)


__all__ = ["MariaDBTrimMixin"]
