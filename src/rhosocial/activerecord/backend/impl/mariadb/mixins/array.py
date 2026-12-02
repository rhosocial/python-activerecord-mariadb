# src/rhosocial/activerecord/backend/impl/mariadb/mixins/array.py
"""MariaDB array support mixin."""
from typing import Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.functions import ArrayOperation

_SUGGESTION_ARRAY = "MariaDB does not support native array types. Use JSON arrays instead."


class MariaDBArrayMixin:
    """MariaDB array support — not natively supported."""
    # Each member answers its own question; there is no group-level gate.
    __capability_gate__ = False

    # MariaDB has no native array type, constructor or subscript operator; the
    # substitutes are JSON arrays (see ``MariaDBDialect.suggest_substitute_types``).
    # Declared here so the generic ArrayMixin members resolve to this backend
    # rather than leaving ``generic:array`` partially composed.

    def supports_array_type(self) -> bool:
        """Whether a native array column type exists."""
        return False

    def supports_array_constructor(self) -> bool:
        """Whether an ``ARRAY[...]`` constructor exists."""
        return False

    def supports_array_access(self) -> bool:
        """Whether subscript access (``a[1]``) exists."""
        return False

    def format_array_expression(self, expr: "ArrayOperation") -> Tuple[str, tuple]:
        """Format array expression - not supported."""
        raise UnsupportedFeatureError(self.name, "Array operations", _SUGGESTION_ARRAY)


__all__ = ['MariaDBArrayMixin']
