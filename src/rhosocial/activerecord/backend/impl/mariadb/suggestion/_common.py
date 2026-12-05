# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/_common.py
"""Shared helpers, constants and base class for MariaDB's partition suggestions.

The eight partition suggestion mixins answer "how is each partition operation
done here" with expression nodes rather than SQL text. They all read the same
caller-owned, engine-neutral ``plan`` shape and build the same ``PARTITION BY``
clauses, so that shared knowledge lives here: the normalisation/field helpers,
the supported-strategy words, the clause builder, and a common base class the
eight mixins inherit.

MariaDB mirrors MySQL's partitioning grammar. The clause/statement nodes come
from this backend's ``expression.query_parts.partition`` and
``expression.operators.partition`` modules; the suggestion value objects and
the generic ``DROP TABLE`` statement come from core. The ``SUBPARTITION BY``
node the build suggestion appends to a RANGE/LIST parent is built here too,
from the request's subpartition declaration.

Each mixin keeps only its own ``suggest_partition_<x>()`` method plus that
method's dedicated imports. Behaviour is unchanged by the split.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

from ....expression import Column
from ....expression.objects import Table
from ....suggestion.definitions import (
    PartitionStrategy,
    partition_property_reports,
)
from ..expression.query_parts.partition import (
    MariaDBPartitionByHash,
    MariaDBPartitionByKey,
    MariaDBPartitionByList,
    MariaDBPartitionByListColumns,
    MariaDBPartitionByRange,
    MariaDBPartitionByRangeColumns,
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

    A strategy is now an expression node (``PartitionByClause``), which carries
    its word in ``.word``/``.method``. A ``PartitionStrategy`` member carries
    it in ``.value`` and a bare word is itself; all three spell the same word.
    """
    value = getattr(strategy, "word", None)
    if not isinstance(value, str):
        value = getattr(strategy, "method", None)
    if not isinstance(value, str):
        value = getattr(strategy, "value", strategy)
    if not isinstance(value, str):
        return None
    word = " ".join(value.strip().upper().split())
    return word or None


def _field(plan: object, names: Sequence[str], default: Any = None) -> Any:
    """Read the first present field of ``plan``, by attribute or by key."""
    if plan is None:
        return default
    if isinstance(plan, dict):
        for name in names:
            if name in plan:
                return plan[name]
        return default
    for name in names:
        value = getattr(plan, name, None)
        if value is not None:
            return value
    return default


def _properties(
    requested: Sequence[str],
    honoured: Sequence[str],
    reasons: Optional[Mapping[str, str]] = None,
):
    """Build one report per requested plan property, in request order."""
    return partition_property_reports(requested, honoured, reasons)


def _table(dialect: Any, plan: object) -> Optional[Table]:
    """Resolve the plan's target table to a MariaDB-owned ``Table`` object.

    A suggestion may only name a table the caller supplied. Inventing a neutral
    table when a plan carries none would produce executable DDL against a table
    nobody declared, so an unnamed target is reported as ``None`` and every
    caller refuses instead.
    """
    table = _field(plan, ("table", "table_name"))
    if isinstance(table, Table):
        return table
    if isinstance(table, str) and table.strip():
        return Table(dialect, table)
    return None


def _definitions(plan: object) -> tuple:
    """Return the plan's partition definitions in declaration order."""
    definitions = _field(plan, ("definitions", "partitions"), ())
    if definitions is None:
        return ()
    if isinstance(definitions, (str, bytes)):
        return ()
    return tuple(definitions)


def _keys(dialect: Any, plan: object) -> tuple:
    """Return the plan's partition keys as renderable expression nodes."""
    keys = _field(plan, ("keys", "partition_keys", "expression"), ())
    if keys is None:
        return ()
    if isinstance(keys, (str, bytes)) or hasattr(keys, "to_sql"):
        keys = (keys,)
    result = []
    for key in keys:
        if hasattr(key, "to_sql"):
            result.append(key)
        elif isinstance(key, str):
            result.append(Column(dialect, key))
    return tuple(result)


def _count(plan: object, default: int = 1) -> int:
    """Return a positive partition count for COALESCE/HASH clauses."""
    count = _field(plan, ("count", "partitions_count"))
    if isinstance(count, int) and not isinstance(count, bool) and count > 0:
        return count
    return default


def _names(plan: object, definitions: tuple) -> tuple:
    """Return partition names for DROP, from the plan or its definitions."""
    names = _field(plan, ("partition_names", "partitions", "names", "partition"), ())
    if isinstance(names, str) or not isinstance(names, (list, tuple)):
        names = (names,)
    result = []
    for name in names:
        if isinstance(name, str):
            result.append(name)
        elif getattr(name, "name", None):
            result.append(name.name)
    if not result:
        result = [
            definition.name for definition in definitions if getattr(definition, "name", None)
        ]
    return tuple(result)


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


def _subpartition_clause(dialect: Any, spec: object, keys: tuple) -> Any:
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
        getattr(spec, "strategy", None),
        expression=keys[0],
        count=getattr(spec, "count", None),
        definitions=tuple(getattr(spec, "definitions", None) or ()) or None,
    )


class _MariaDBPartitionSuggestionBase:
    """Common base for MariaDB's eight partition suggestion mixins.

    It carries the shared plan-reading helpers above (as module functions,
    used explicitly with the dialect) so every suggestion reads the same plan
    shape; it adds no protocol methods of its own.
    """
