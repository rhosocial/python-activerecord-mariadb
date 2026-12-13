# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/_common.py
"""Shared helpers, constants and base class for MariaDB's partition suggestions.

Each partition operation has its own protocol, method and value class. The
mixins share only request normalisation, property reports and expression
construction; none of these helpers dispatches between operations.

MariaDB mirrors MySQL's partitioning grammar. The clause/statement nodes come
from this backend's ``expression.query_parts.partition`` and
``expression.operators.partition`` modules; the suggestion value objects and
the generic ``DROP TABLE`` statement come from core. The ``SUBPARTITION BY``
node the build suggestion appends to a RANGE/LIST parent is built here too,
from the request's subpartition declaration.

Each mixin keeps its own ``suggest_partition_<x>()`` method and returns the
operation's own frozen value class.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Optional, Sequence, Type

from ....expression import Column
from ....expression.bases.bases import BaseExpression
from ....expression.objects import Table
from ....expression.statements import PartitionDefinitionExpression
from ....suggestion.definitions import (
    PartitionOperation,
    PartitionProperty,
    PartitionRequest,
    PartitionStrategy,
    PartitionSubpartition,
    SuggestionAnswerStatus,
    SuggestionValueState,
    partition_property_reports,
)
from ..expression.query_parts.partition import (
    MariaDBPartitionByHash,
    MariaDBPartitionByKey,
    MariaDBPartitionByList,
    MariaDBPartitionByListColumns,
    MariaDBPartitionByRange,
    MariaDBPartitionByRangeColumns,
    MariaDBPartitionValue,
    MariaDBSubpartitionClause,
)

#: The eight strategies MariaDB spells in ``PARTITION BY``. The members carry
#: the words they spell, and a normalized word hashes to its member, so a word
#: and its member answer the same membership question.
_SUPPORTED = frozenset(
    {
        PartitionStrategy.RANGE,
        PartitionStrategy.RANGE_COLUMNS,
        PartitionStrategy.LIST,
        PartitionStrategy.LIST_COLUMNS,
        PartitionStrategy.HASH,
        PartitionStrategy.LINEAR_HASH,
        PartitionStrategy.KEY,
        PartitionStrategy.LINEAR_KEY,
    }
)

#: The bounded strategies, whose definitions carry an upper bound.
_RANGE_WORDS = frozenset({PartitionStrategy.RANGE, PartitionStrategy.RANGE_COLUMNS})

#: The strategies a partition count alters in place (COALESCE).
_HASH_WORDS = frozenset(
    {
        PartitionStrategy.HASH,
        PartitionStrategy.LINEAR_HASH,
        PartitionStrategy.KEY,
        PartitionStrategy.LINEAR_KEY,
    }
)

#: The strategies whose grammar accepts a ``SUBPARTITION BY`` clause.
_RANGE_LIST_WORDS = _RANGE_WORDS | frozenset(
    {PartitionStrategy.LIST, PartitionStrategy.LIST_COLUMNS}
)


def _word(strategy: object) -> Optional[str]:
    """Return the normalised ``PARTITION BY`` word for a strategy value.

    A strategy is either a ``PartitionStrategy`` member, which carries the
    word in ``.value``, or a bare word. Both spell the same word.
    """
    if isinstance(strategy, PartitionStrategy):
        value: object = strategy.value
    elif isinstance(strategy, str):
        value = strategy
    else:
        value = None
    if not isinstance(value, str):
        return None
    word = " ".join(value.strip().upper().split())
    return word or None


def _table(dialect: Any, plan: object) -> Optional[Table]:
    """Resolve the plan's target table to a MariaDB-owned ``Table`` object.

    A suggestion may only name a table the caller supplied. Inventing a neutral
    table when a plan carries none would produce executable DDL against a table
    nobody declared, so an unnamed target is reported as ``None`` and every
    caller refuses instead.
    """
    if isinstance(plan, PartitionRequest):
        table = plan.table
    elif isinstance(plan, Mapping):
        table = plan.get("table", plan.get("table_name"))
    else:
        table = None
    if isinstance(table, Table):
        return table
    if isinstance(table, str) and table.strip():
        return Table(dialect, table)
    return None


def _definitions(plan: object) -> tuple:
    """Return the plan's partition definitions in declaration order."""
    if isinstance(plan, PartitionRequest):
        definitions = plan.definitions
    elif isinstance(plan, Mapping):
        definitions = plan.get("definitions", plan.get("partitions", ()))
    else:
        definitions = ()
    if definitions is None:
        return ()
    if isinstance(definitions, (str, bytes)):
        return ()
    return tuple(definitions)


def _keys(dialect: Any, plan: object) -> tuple:
    """Return the plan's partition keys as renderable expression nodes."""
    if isinstance(plan, (PartitionRequest, PartitionSubpartition)):
        keys = plan.keys
    elif isinstance(plan, Mapping):
        keys = plan.get("keys", plan.get("partition_keys", plan.get("expression", ())))
    else:
        keys = ()
    if keys is None:
        return ()
    if isinstance(keys, (str, bytes)) or isinstance(keys, BaseExpression):
        keys = (keys,)
    result = []
    for key in keys:
        if isinstance(key, BaseExpression):
            result.append(key)
        elif isinstance(key, str):
            result.append(Column(dialect, key))
    return tuple(result)


def _count(plan: object, default: int = 1) -> int:
    """Return a positive partition count for COALESCE/HASH clauses."""
    if isinstance(plan, PartitionRequest):
        count = plan.count
    elif isinstance(plan, Mapping):
        count = plan.get("count", plan.get("partitions_count"))
    else:
        count = None
    if isinstance(count, int) and not isinstance(count, bool) and count > 0:
        return count
    return default


def _names(plan: object, definitions: tuple) -> tuple:
    """Return partition names for DROP, from the plan or its definitions."""
    if isinstance(plan, PartitionRequest):
        names: object = plan.names
    elif isinstance(plan, Mapping):
        names = plan.get(
            "partition_names",
            plan.get("partitions", plan.get("names", plan.get("partition", ()))),
        )
    else:
        names = ()
    if isinstance(names, str) or not isinstance(names, (list, tuple)):
        names = (names,)
    result = []
    for name in names:
        if isinstance(name, str):
            result.append(name)
        elif isinstance(name, PartitionDefinitionExpression):
            result.append(name.name)
    if not result:
        result = [
            definition.name
            for definition in definitions
            if isinstance(definition, PartitionDefinitionExpression)
        ]
    return tuple(result)


def _properties(
    requested: Sequence[str],
    honoured: Sequence[str],
    reasons: Optional[Mapping[str, str]] = None,
):
    """Build one report per requested plan property, in request order."""
    return partition_property_reports(requested, honoured, reasons)


def _upper_bound(definition: object) -> Any:
    """The comparable upper bound of a RANGE definition, or ``None``.

    ``less_than`` is a tuple of boundary nodes; the last entry is the exclusive
    upper bound. A non-comparable bound (``MAXVALUE`` or an expression) yields
    ``None`` so it is never mistaken for an expired one.
    """
    if not isinstance(definition, PartitionDefinitionExpression):
        return None
    less_than = definition.less_than
    if not isinstance(less_than, (list, tuple)) or not less_than:
        return None
    last = less_than[-1]
    if isinstance(last, MariaDBPartitionValue):
        return last.value
    return None


def _clause(
    dialect: Any,
    word: str,
    keys: tuple,
    definitions: tuple,
    count: int,
    subpartition_by: Optional[MariaDBSubpartitionClause] = None,
) -> Any:
    """Build the MariaDB ``PARTITION BY`` clause node for ``word``.

    The RANGE/LIST forms accept a ``subpartition_by`` clause node and append it
    to the parent clause when one is supplied; HASH and KEY have no such slot
    in MariaDB's grammar, and the gate that keeps a subpartition off them is
    the build suggestion's, not this builder's.
    """
    if word == "RANGE":
        return MariaDBPartitionByRange(
            dialect, keys, partitions=definitions, subpartition_by=subpartition_by
        )
    if word == "RANGE COLUMNS":
        return MariaDBPartitionByRangeColumns(
            dialect, keys, partitions=definitions, subpartition_by=subpartition_by
        )
    if word == "LIST":
        return MariaDBPartitionByList(
            dialect, keys, partitions=definitions, subpartition_by=subpartition_by
        )
    if word == "LIST COLUMNS":
        return MariaDBPartitionByListColumns(
            dialect, keys, partitions=definitions, subpartition_by=subpartition_by
        )
    if word == "HASH":
        return MariaDBPartitionByHash(dialect, keys, partitions_count=count)
    if word == "LINEAR HASH":
        return MariaDBPartitionByHash(dialect, keys, partitions_count=count, linear=True)
    if word == "KEY":
        return MariaDBPartitionByKey(dialect, keys, partitions_count=count)
    if word == "LINEAR KEY":
        return MariaDBPartitionByKey(dialect, keys, partitions_count=count, linear=True)
    return None


def _subpartition_clause(
    dialect: Any, spec: Optional[PartitionSubpartition], keys: tuple
) -> Any:
    """Build MariaDB's ``SUBPARTITION BY`` node from a request declaration.

    The declaration carries the strategy, its keys, the subpartition count and
    any explicit subpartition definitions; the keys reach this already resolved
    to renderable expression nodes, because the caller checks them before a
    clause is built. ``None`` -- no declaration, or no key to render -- builds
    no clause at all.
    """
    if spec is None or not keys:
        return None
    return MariaDBSubpartitionClause(
        dialect,
        spec.strategy,
        keys=tuple(keys),
        count=spec.count,
        definitions=tuple(spec.definitions or ()) or None,
    )


def _valued(
    value_class: Type[Any],
    request: Any,
    operations: Sequence[Any],
    *,
    honoured: Sequence[str] = (),
    reasons: Optional[Mapping[str, str]] = None,
) -> Any:
    """Build an operation-specific ``satisfied`` + ``valued`` answer."""
    return value_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.VALUED,
        operations=tuple(operations),
        property_reports=_properties(request.requested, honoured, reasons),
    )


def _absent(
    value_class: Type[Any],
    request: Any,
    *,
    honoured: Sequence[str] = (),
    reasons: Optional[Mapping[str, str]] = None,
) -> Any:
    """Build a satisfied no-action answer for the requested operation."""
    return value_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.ABSENT,
        property_reports=_properties(request.requested, honoured, reasons),
    )


def _refused(
    value_class: Type[Any],
    request: Any,
    *,
    alternatives: Sequence[PartitionOperation] = (PartitionOperation.BUILD,),
    honoured: Sequence[str] = (),
    reasons: Optional[Mapping[str, str]] = None,
) -> Any:
    """Build an operation-specific refusal with typed alternative operations."""
    return value_class(
        status=SuggestionAnswerStatus.REFUSED,
        state=SuggestionValueState.ABSENT,
        alternatives=tuple(alternatives),
        property_reports=_properties(request.requested, honoured, reasons),
    )


def _unsupported(
    value_class: Type[Any],
    request: Any,
    mechanism: str,
    alternatives: Sequence[PartitionOperation],
) -> Any:
    """Refuse an operation for which MariaDB has no statement."""
    return _refused(
        value_class,
        request,
        alternatives=alternatives,
        reasons={item: mechanism for item in request.requested},
    )


def _named_operation(
    dialect: Any,
    request: Any,
    value_class: Type[Any],
    expression_class: Type[Any],
    probe: Callable[[], bool],
    *,
    strategies: Optional[Sequence[str]] = None,
    alternatives: Sequence[PartitionOperation] = (PartitionOperation.BUILD,),
) -> Any:
    """Answer one ``ALTER TABLE ... <ACTION> PARTITION <names>`` operation."""
    word = _word(request.strategy)
    table = _table(dialect, request)
    names = _names(request, ())
    supported = word in (strategies or _SUPPORTED) and probe()
    honoured = (
        ([PartitionProperty.TABLE] if table is not None else [])
        + ([PartitionProperty.NAMES] if names else [])
    )
    reasons = {
        PartitionProperty.TABLE: "no target table was supplied",
        PartitionProperty.NAMES: "no partition names were supplied",
    }
    if not supported:
        reasons[PartitionProperty.STRATEGY] = f"unsupported partition strategy: {word or 'none'}"
        return _refused(
            value_class,
            request,
            alternatives=alternatives,
            honoured=honoured,
            reasons=reasons,
        )
    if table is None:
        return _refused(
            value_class,
            request,
            alternatives=alternatives,
            honoured=honoured,
            reasons=reasons,
        )
    if not names:
        return _absent(value_class, request, honoured=honoured, reasons=reasons)
    return _valued(
        value_class,
        request,
        (expression_class(dialect, table, names),),
        honoured=honoured,
        reasons=reasons,
    )


class _MariaDBPartitionSuggestionBase:
    """Marker base shared by MariaDB's per-operation partition mixins."""
