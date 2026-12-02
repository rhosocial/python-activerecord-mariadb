# src/rhosocial/activerecord/backend/impl/mariadb/mixins/string_ops.py
"""MariaDB spellings of the string-operation nodes.

MariaDB renders ``REPEAT``, ``LPAD`` and ``RPAD`` in the same form the shared
mixins use, so the bodies delegate rather than repeat the arithmetic. The
methods are declared here so every member of the group resolves to this
backend instead of leaving ``generic:string_ops`` partially composed.
"""
from typing import Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.functions.advanced_functions import (
        LpadFunction,
        RepeatFunction,
        RpadFunction,
    )


class MariaDBStringOpsMixin:
    """TRIM-family formatters, resolved to MariaDB."""

    # Pure formatters: each node's own spelling is the answer, so no gate.
    __capability_gate__ = False

    def format_repeat_expression(self, expr: "RepeatFunction") -> Tuple[str, tuple]:
        """Render ``REPEAT(expr, count)`` through the shared formatter."""
        return super().format_repeat_expression(expr)

    def format_lpad_expression(self, expr: "LpadFunction") -> Tuple[str, tuple]:
        """Render ``LPAD(expr, length, pad)`` through the shared formatter."""
        return super().format_lpad_expression(expr)

    def format_rpad_expression(self, expr: "RpadFunction") -> Tuple[str, tuple]:
        """Render ``RPAD(expr, length, pad)`` through the shared formatter."""
        return super().format_rpad_expression(expr)


__all__ = ["MariaDBStringOpsMixin"]
