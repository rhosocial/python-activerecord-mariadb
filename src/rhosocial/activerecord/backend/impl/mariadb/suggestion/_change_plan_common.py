# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/_change_plan_common.py
"""Shared readers for MariaDB's four change-point suggestion protocols.

Core freezes a change point's old/new declarations with ``migration._freeze``:
an expression becomes ``("params", ((field, value), ...))``, while a plain
scalar survives unchanged. The four suggestion mixins therefore read the same
shape: they ask for a field by name, compare two projections by a canonical
key, and turn a projection back into a *real* expression node only where the
projection carries enough information to do so honestly.

Nothing here formats SQL. Nodes are created from existing expression classes and
formatted later by the dialect, in the usual expression -> formatter direction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence

from ....expression.bases.bases import BaseExpression
from ....expression.objects import SchemaObject, Table
from ....expression.statements import AlterTableStatement, TableConstraint
from ....suggestion.definitions.change_plan import (
    ChangePointFallback,
    change_point_reports,
)
from ....suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)


def params_of(value: Any) -> Optional[Dict[str, Any]]:
    """Return the constructor parameters of a node or a frozen projection.

    ``None`` means the value carries no parameter map (a bare string, a
    ``("repr", ...)`` fallback, or anything else that cannot be read). A node
    is read through its own ``get_params()``, so a caller that hands the point
    real expression instances is handled the same way as core's frozen ones.
    """
    if value is None:
        return None
    if isinstance(value, BaseExpression):
        try:
            raw = value.get_params()
        except Exception:  # pragma: no cover - a malformed node is not ours
            return None
        return dict(raw) if isinstance(raw, dict) else None
    if isinstance(value, tuple) and len(value) == 2 and value[0] == "params":
        pairs = value[1]
        if isinstance(pairs, (list, tuple)):
            result: Dict[str, Any] = {}
            for pair in pairs:
                if isinstance(pair, (list, tuple)) and len(pair) == 2:
                    result[str(pair[0])] = pair[1]
            return result
    return None


def canonical(value: Any) -> Any:
    """A hashable, comparable key for a node or a frozen projection.

    Two projections with the same fields and values get the same key, which is
    what a change point needs in order to tell "added" from "dropped" without
    asking a dialect to format either one.
    """
    params = params_of(value)
    if params is not None:
        return ("params", tuple(sorted((key, canonical(item)) for key, item in params.items())))
    if isinstance(value, dict):
        return ("dict", tuple(sorted((str(key), canonical(item)) for key, item in value.items())))
    if isinstance(value, (list, tuple)):
        return tuple(canonical(item) for item in value)
    try:
        hash(value)
    except TypeError:
        return ("repr", repr(value))
    return value


def name_of(value: Any) -> Optional[str]:
    """The declared name of a node or projection, when it has a usable one."""
    params = params_of(value)
    if params is not None:
        name = params.get("name")
    elif isinstance(value, SchemaObject):
        name = value.name
    elif isinstance(value, TableConstraint):
        name = value.name
    else:
        name = None
    return name if isinstance(name, str) and name.strip() else None


def table_for(dialect: Any, table_name: Any) -> Optional[Table]:
    """Resolve the point's table name to a MariaDB-owned ``Table`` object.

    A change point without a table name cannot name a target for an ALTER
    TABLE; callers refuse the point rather than inventing a placeholder.
    """
    if not isinstance(table_name, str) or not table_name.strip():
        return None
    return Table(dialect, table_name)


def one_statement(dialect: Any, table: Table, action: Any) -> AlterTableStatement:
    """Wrap one ALTER TABLE action in its own statement.

    An expression maps to one SQL statement, and MariaDB's ``ALTER TABLE``
    grammar may not combine arbitrary actions; one action per statement keeps
    every returned operation executable on its own.
    """
    return AlterTableStatement(dialect, table, action)


def _fallbacks(
    alternatives: Sequence[ChangePointFallback],
) -> tuple:
    """Coerce the fallback kinds and reject a bare string."""
    result = tuple(
        ChangePointFallback(item) if isinstance(item, str) else item for item in alternatives
    )
    for item in result:
        if not isinstance(item, ChangePointFallback):
            raise TypeError(f"alternatives must be ChangePointFallback members, got {item!r}")
    return result


def _reports(request: Any, honoured: Sequence[Any], reasons: Optional[Mapping[Any, str]]):
    return change_point_reports(request.requested, honoured, reasons)


#: Why a requested property that did not decide the answer has no honoured report.
UNUSED_PROPERTY_REASON = (
    "the answer is decided from the other request facts; this one was not needed"
)


def _consumed_reports(request: Any, consumed: Optional[Sequence[Any]]):
    """Split a request's properties into consumed and merely-requested ones."""
    if consumed is None:
        return request.requested, None
    honoured = tuple(item for item in request.requested if item in consumed)
    reasons = {item: UNUSED_PROPERTY_REASON for item in request.requested if item not in consumed}
    return honoured, reasons


def refused(
    answer_class: Any,
    request: Any,
    *,
    reason: str,
    alternatives: Sequence[ChangePointFallback],
    reasons: Optional[Mapping[Any, str]] = None,
) -> Any:
    """Create a family's typed refusal with its evidence.

    ``reason`` explains the refusal; ``alternatives`` names the mechanisms a
    caller still has, in the closed ``ChangePointFallback`` vocabulary. Every
    requested property is reported as not honoured, each with a reason so a
    report cannot be read as a silent hole.
    """
    report_reasons = (
        dict(reasons) if reasons is not None else {item: reason for item in request.requested}
    )
    return answer_class(
        status=SuggestionAnswerStatus.REFUSED,
        state=SuggestionValueState.ABSENT,
        alternatives=_fallbacks(alternatives),
        reason=reason,
        property_reports=_reports(request, (), report_reasons),
    )


def valued(
    answer_class: Any,
    request: Any,
    operations: Sequence[Any],
    *,
    consumed: Optional[Sequence[Any]] = None,
) -> Any:
    """Create a family's satisfied answer that carries an operation chain."""
    honoured, reasons = _consumed_reports(request, consumed)
    return answer_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.VALUED,
        operations=tuple(operations),
        property_reports=_reports(request, honoured, reasons),
    )


def absent(
    answer_class: Any,
    request: Any,
    *,
    reason: str = "",
    consumed: Optional[Sequence[Any]] = None,
) -> Any:
    """Create a family's satisfied answer with no action to take."""
    honoured, reasons = _consumed_reports(request, consumed)
    return answer_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.ABSENT,
        reason=reason,
        property_reports=_reports(request, honoured, reasons),
    )


@dataclass(frozen=True)
class _PartitionPlan:
    """Minimal caller-owned plan read by the existing partition suggestions."""

    table: Table
    definitions: tuple = ()
    cutoff: object = None
    count: object = None
