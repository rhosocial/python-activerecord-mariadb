# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_maintenance_suggestion.py
"""MariaDB's partition-maintenance answers.

One protocol, one method, nineteen operations: the request's ``operation``
field chooses the branch that answers, so a new operation needs no new protocol
and a backend that answers it is never structurally absent for it.

MariaDB mirrors MySQL's partitioning grammar, so the split from the eight
per-lifecycle mixins is behaviour-neutral for build/add/drop/split/retention.
The old ``table_alter`` mode field is gone and its two modes are now two
operations (``remove_partitioning`` and ``coalesce``) a caller names directly.
``REORGANIZE PARTITION ... INTO`` stays MariaDB's mechanism for split; it is
named in ``reason`` rather than becoming an operation of its own.

Operations MariaDB spells natively (build/add/drop/split/coalesce/remove
partitioning/table drop, and retention as a DROP PARTITION chain) stay
capability-gated as before. detach/attach/merge/move/exchange and the
table-wide analyze/check/optimize/rebuild/repair have no MariaDB statement, so
they refuse and name a fallback instead of inventing one.
"""

from __future__ import annotations

from typing import Any, Optional

from ....expression import DropTableStatement
from ....suggestion import (
    PartitionFallback,
    PartitionOperation,
    PartitionProperty,
    PartitionRequest,
    PartitionStrategy,
    partition_no_action,
    partition_refusal,
    partition_valued,
)
from ..expression.operators.partition import (
    MariaDBAddPartitionExpression,
    MariaDBCoalescePartitionExpression,
    MariaDBDropPartitionExpression,
    MariaDBReorganizePartitionExpression,
    MariaDBRemovePartitioningExpression,
)
from ._common import (
    _HASH_WORDS,
    _RANGE_LIST_WORDS,
    _RANGE_WORDS,
    _SUPPORTED,
    _MariaDBPartitionSuggestionBase,
    _clause,
    _count,
    _definitions,
    _keys,
    _names,
    _subpartition_clause,
    _table,
    _word,
)

__all__ = ["MariaDBPartitionMaintenanceSuggestionMixin"]


# -- build ------------------------------------------------------------------ #


def _subpartition_refusal(word, spec, keys):
    """Why the request's subpartition cannot be appended, or ``None`` if it can.

    MariaDB spells ``SUBPARTITION BY`` only after a RANGE or LIST parent, only
    on a server that reports subpartitioning, and the clause node needs at
    least one key expression (it renders the whole column list). Refusing here
    keeps an unusable declaration from becoming a node that raises when the
    caller renders it.
    """
    if spec is None:
        return None
    if word not in _RANGE_LIST_WORDS:
        return f"subpartitioning needs a RANGE or LIST parent, not {word or 'this strategy'}"
    if not keys:
        return "a subpartition clause needs at least one key column"
    return None


def _build(self, request):
    """The inline ``CREATE TABLE`` ``PARTITION BY`` clause."""
    word = _word(request.strategy)
    keys = _keys(self, request)
    definitions = _definitions(request)
    subpartition = getattr(request, "subpartition", None)
    sub_keys = _keys(self, subpartition) if subpartition is not None else ()
    sub_refusal = _subpartition_refusal(word, subpartition, sub_keys)
    supported = word in _SUPPORTED
    keys_ok = bool(keys) or word in (PartitionStrategy.KEY, PartitionStrategy.LINEAR_KEY)
    honoured = (
        ([PartitionProperty.STRATEGY] if supported else [])
        + ([PartitionProperty.KEYS] if keys_ok else [])
        + ([PartitionProperty.DEFINITIONS] if definitions else [])
        + ([PartitionProperty.COUNT] if word in _HASH_WORDS else [])
        + (
            [PartitionProperty.SUBPARTITION]
            if sub_refusal is None and subpartition is not None
            else []
        )
    )
    reasons = {
        PartitionProperty.STRATEGY: f"unsupported partition strategy: {word or 'none'}",
        PartitionProperty.KEYS: f"no partition key supplied for {word}",
        PartitionProperty.DEFINITIONS: f"no partition definitions supplied for {word}",
        PartitionProperty.SUBPARTITION: sub_refusal
        or "the request declares no subpartition",
    }

    if not supported:
        return partition_refusal(
            request,
            f"unsupported partition strategy: {word or 'none'}",
            honoured=honoured,
            reasons=reasons,
        )
    if not keys_ok and word not in (PartitionStrategy.KEY, PartitionStrategy.LINEAR_KEY):
        # HASH/RANGE/LIST need a key from the caller. Inventing one would
        # declare a partition on a column nobody asked for.
        return partition_refusal(
            request,
            f"no partition key supplied for {word}",
            honoured=honoured,
            reasons=reasons,
        )
    if subpartition is not None and sub_refusal is not None:
        return partition_refusal(
            request, sub_refusal, honoured=honoured, reasons=reasons
        )
    clause = _clause(
        self,
        word,
        keys,
        definitions,
        _count(request),
        subpartition_by=_subpartition_clause(self, subpartition, sub_keys),
    )
    if clause is None:
        return partition_refusal(
            request, f"cannot build a {word} clause", honoured=honoured, reasons=reasons
        )
    return partition_valued(request, (clause,), honoured=tuple(honoured))


# -- add -------------------------------------------------------------------- #


def _add(self, request):
    """``ALTER TABLE ... ADD PARTITION``."""
    word = _word(request.strategy)
    table = _table(self, request)
    definitions = _definitions(request)
    supported = word in _SUPPORTED and getattr(self, "supports_add_partition", lambda: True)()
    honoured = (
        ([PartitionProperty.TABLE] if table is not None else [])
        + ([PartitionProperty.DEFINITIONS] if definitions else [])
    )
    reasons = {
        PartitionProperty.TABLE: "no target table was supplied",
        PartitionProperty.DEFINITIONS: "no partition definitions were supplied",
    }
    if not supported:
        return partition_refusal(
            request,
            f"ADD PARTITION is unavailable for {word or 'this strategy'}",
            honoured=honoured,
            reasons=reasons,
        )
    if table is None:
        return partition_refusal(
            request, "no target table was supplied", honoured=honoured, reasons=reasons
        )
    if not definitions:
        return partition_refusal(
            request,
            "no partition definitions were supplied",
            honoured=honoured,
            reasons=reasons,
        )
    return partition_valued(
        request,
        (MariaDBAddPartitionExpression(self, table, definitions),),
        honoured=tuple(honoured),
    )


# -- drop ------------------------------------------------------------------- #


def _drop(self, request):
    """``ALTER TABLE ... DROP PARTITION`` for the named partitions."""
    word = _word(request.strategy)
    definitions = _definitions(request)
    names = _names(request, definitions)
    table = _table(self, request)
    supported = word in _SUPPORTED and getattr(self, "supports_drop_partition", lambda: True)()
    honoured = (
        ([PartitionProperty.TABLE] if table is not None else [])
        + ([PartitionProperty.NAMES] if names else [])
    )
    reasons = {
        PartitionProperty.TABLE: "no target table was supplied",
        PartitionProperty.NAMES: "no partitions to drop were named",
    }
    if not supported:
        return partition_refusal(
            request,
            f"DROP PARTITION is unavailable for {word or 'this strategy'}",
            honoured=honoured,
            reasons=reasons,
        )
    if table is None:
        return partition_refusal(
            request, "no target table was supplied", honoured=honoured, reasons=reasons
        )
    if not names:
        return partition_no_action(
            request,
            "no partitions to drop were named, so there is nothing to drop",
            honoured=honoured,
            reasons=reasons,
        )
    return partition_valued(
        request,
        (MariaDBDropPartitionExpression(self, table, names),),
        honoured=tuple(honoured),
    )


# -- split ------------------------------------------------------------------ #


def _split(self, request):
    """``REORGANIZE PARTITION ... INTO`` -- MariaDB's way to split a partition."""
    word = _word(request.strategy)
    table = _table(self, request)
    source = request.source
    target = tuple(request.target)
    supported = (
        word in _SUPPORTED and getattr(self, "supports_reorganize_partition", lambda: True)()
    )
    has_source = isinstance(source, str) and bool(source.strip())
    honoured = (
        ([PartitionProperty.TABLE] if table is not None else [])
        + ([PartitionProperty.SOURCE] if has_source else [])
        + ([PartitionProperty.TARGET] if target else [])
    )
    reasons = {
        PartitionProperty.TABLE: "no target table was supplied",
        PartitionProperty.SOURCE: "no partition to split was named",
        PartitionProperty.TARGET: "no target definitions were supplied",
    }
    if not supported:
        return partition_refusal(
            request,
            f"REORGANIZE PARTITION is unavailable for {word or 'this strategy'}",
            honoured=honoured,
            reasons=reasons,
        )
    if table is None:
        return partition_refusal(
            request, "no target table was supplied", honoured=honoured, reasons=reasons
        )
    if not has_source:
        return partition_refusal(
            request,
            "no partition to split was named",
            honoured=honoured,
            reasons=reasons,
        )
    if not target:
        return partition_refusal(
            request,
            "no target definitions were supplied",
            honoured=honoured,
            reasons=reasons,
        )
    return partition_valued(
        request,
        (MariaDBReorganizePartitionExpression(self, table, source, target),),
        honoured=tuple(honoured),
    )


# -- retention -------------------------------------------------------------- #


def _upper_bound(definition):
    """The comparable upper bound of a RANGE definition, or ``None``.

    ``less_than`` is a tuple of ``MariaDBPartitionValue`` nodes; the last entry
    is the exclusive upper bound. A non-comparable bound (``MAXVALUE`` or an
    expression) yields ``None`` so it is never mistaken for an expired one.
    """
    less_than = getattr(definition, "less_than", None)
    if not isinstance(less_than, (list, tuple)) or not less_than:
        return None
    return getattr(less_than[-1], "value", None)


def _retention(self, request):
    """One ``DROP PARTITION`` per RANGE definition expired by the cutoff."""
    word = _word(request.strategy)
    cutoff = request.cutoff
    table = _table(self, request)
    definitions = _definitions(request)
    supported = word in _RANGE_WORDS and getattr(
        self, "supports_drop_partition", lambda: True
    )()
    honoured = (
        ([PartitionProperty.STRATEGY] if word in _RANGE_WORDS else [])
        + ([PartitionProperty.CUTOFF] if cutoff is not None else [])
        + ([PartitionProperty.TABLE] if table is not None else [])
        + ([PartitionProperty.DEFINITIONS] if definitions else [])
    )
    reasons = {
        PartitionProperty.STRATEGY: f"retention needs a RANGE strategy, not {word or 'none'}",
        PartitionProperty.CUTOFF: "retention needs a cutoff date",
        PartitionProperty.TABLE: "no target table was supplied",
        PartitionProperty.DEFINITIONS: "no partition definitions were supplied",
    }
    if not supported:
        return partition_refusal(
            request,
            f"retention needs a RANGE strategy, not {word or 'none'}",
            honoured=honoured,
            reasons=reasons,
        )
    if cutoff is None:
        # Retention is cutoff-driven. Dropping every bounded partition when
        # no cutoff is given would retire live data, so refuse instead.
        return partition_refusal(
            request, "retention needs a cutoff date", honoured=honoured, reasons=reasons
        )
    candidates = []
    for definition in definitions:
        bound = _upper_bound(definition)
        if bound is None:
            continue
        try:
            expired = bound <= cutoff
        except TypeError:
            # Incomparable bound (e.g. a MAXVALUE sentinel): not dated.
            continue
        if expired:
            candidates.append(definition)
    if not candidates:
        return partition_no_action(
            request,
            "no partition is at or below the cutoff, so nothing needs dropping",
            honoured=tuple(honoured),
            reasons=reasons,
        )
    if table is None:
        return partition_refusal(
            request, "no target table was supplied", honoured=honoured, reasons=reasons
        )
    return partition_valued(
        request,
        tuple(
            MariaDBDropPartitionExpression(self, table, (definition.name,))
            for definition in candidates
        ),
        honoured=tuple(honoured),
    )


# -- coalesce / remove_partitioning ---------------------------------------- #


def _coalesce(self, request):
    """``COALESCE PARTITION`` -- shrink a HASH/KEY table by count."""
    word = _word(request.strategy)
    table = _table(self, request)
    honoured = (
        ([PartitionProperty.TABLE] if table is not None else [])
        + ([PartitionProperty.STRATEGY] if word in _HASH_WORDS else [])
        + ([PartitionProperty.COUNT] if word in _HASH_WORDS else [])
    )
    reasons = {
        PartitionProperty.TABLE: "no target table was supplied",
        PartitionProperty.STRATEGY: f"no in-place alteration for {word or 'this strategy'}",
    }
    if table is None:
        return partition_refusal(
            request, "no target table was supplied", honoured=honoured, reasons=reasons
        )
    if word in _HASH_WORDS:
        if not getattr(self, "supports_coalesce_partition", lambda: True)():
            return partition_refusal(
                request,
                "COALESCE PARTITION is unavailable on this server",
                honoured=honoured,
                reasons=reasons,
            )
        return partition_valued(
            request,
            (MariaDBCoalescePartitionExpression(self, table, _count(request)),),
            honoured=tuple(honoured),
        )
    return partition_refusal(
        request,
        f"no in-place alteration for {word or 'this strategy'}",
        alternatives=(PartitionFallback.REMOVE_PARTITIONING,),
        honoured=honoured,
        reasons=reasons,
    )


def _remove_partitioning(self, request):
    """``ALTER TABLE ... REMOVE PARTITIONING`` in place, keeping the table."""
    word = _word(request.strategy)
    table = _table(self, request)
    supported = word in _RANGE_LIST_WORDS
    honoured = (
        ([PartitionProperty.TABLE] if table is not None else [])
        + ([PartitionProperty.STRATEGY] if supported else [])
    )
    reasons = {
        PartitionProperty.TABLE: "no target table was supplied",
        PartitionProperty.STRATEGY: f"no in-place alteration for {word or 'this strategy'}",
    }
    if table is None:
        return partition_refusal(
            request, "no target table was supplied", honoured=honoured, reasons=reasons
        )
    if not supported:
        return partition_refusal(
            request,
            f"no in-place alteration for {word or 'this strategy'}",
            alternatives=(PartitionFallback.TABLE_DROP,),
            honoured=honoured,
            reasons=reasons,
        )
    if not getattr(self, "supports_remove_partitioning", lambda: True)():
        return partition_refusal(
            request,
            "REMOVE PARTITIONING is unavailable on this server",
            alternatives=(PartitionFallback.TABLE_DROP,),
            honoured=honoured,
            reasons=reasons,
        )
    return partition_valued(
        request,
        (MariaDBRemovePartitioningExpression(self, table),),
        honoured=tuple(honoured),
    )


# -- table_drop ------------------------------------------------------------- #


def _table_drop(self, request):
    """Drop the whole table; unpartition first where the server supports it."""
    table = _table(self, request)
    honoured = [PartitionProperty.TABLE] if table is not None else []
    reasons = {PartitionProperty.TABLE: "no target table was supplied"}
    if table is None:
        return partition_refusal(
            request, "no target table was supplied", honoured=honoured, reasons=reasons
        )
    operations = []
    if getattr(self, "supports_remove_partitioning", lambda: True)():
        operations.append(MariaDBRemovePartitioningExpression(self, table))
    operations.append(DropTableStatement(self, table))
    return partition_valued(request, tuple(operations), honoured=tuple(honoured))


# -- the operations MariaDB has no statement for --------------------------- #


def _unspellable(self, request, mechanism, alternatives):
    """One shared refusal for the operations with no MariaDB statement."""
    return partition_refusal(
        request,
        mechanism,
        alternatives=alternatives,
        honoured=(),
        reasons={item: mechanism for item in request.requested},
    )


def _merge(self, request):
    """No ``MERGE PARTITION`` DDL; COALESCE is the only folding operation."""
    return partition_refusal(
        request,
        "MariaDB has no MERGE PARTITION DDL; COALESCE PARTITION only shrinks "
        "HASH/KEY tables by count",
        alternatives=(PartitionFallback.COALESCE,),
        honoured=(),
        reasons={item: "MERGE PARTITION is unavailable" for item in request.requested},
    )


def _detach(self, request):
    """No DETACH PARTITION: the table stays whole in MariaDB's grammar."""
    return _unspellable(
        self,
        request,
        "MariaDB has no DETACH PARTITION statement",
        (PartitionFallback.DETACH_ATTACH,),
    )


def _attach(self, request):
    """No ATTACH PARTITION: add the partition then fill it."""
    return _unspellable(
        self,
        request,
        "MariaDB has no ATTACH PARTITION statement",
        (PartitionFallback.ADD_PARTITION,),
    )


def _exchange(self, request):
    """No ``EXCHANGE PARTITION`` statement in MariaDB's grammar."""
    return _unspellable(
        self,
        request,
        "MariaDB has no EXCHANGE PARTITION statement",
        (PartitionFallback.MANUAL_MIGRATION,),
    )


def _move(self, request):
    """No ``MOVE PARTITION`` statement; rebuild is the portable route."""
    return _unspellable(
        self,
        request,
        "MariaDB has no MOVE PARTITION statement",
        (PartitionFallback.REBUILD,),
    )


def _truncate(self, request):
    """No per-partition ``TRUNCATE PARTITION`` in MariaDB's grammar."""
    return _unspellable(
        self,
        request,
        "MariaDB has no per-partition TRUNCATE statement; drop and re-add the "
        "partition to empty it",
        (PartitionFallback.TRUNCATE, PartitionFallback.REBUILD),
    )


def _analyze(self, request):
    """``ANALYZE TABLE`` covers the table, not one partition by name."""
    return _unspellable(
        self,
        request,
        "MariaDB has no per-partition ANALYZE; ANALYZE TABLE covers the table",
        (PartitionFallback.ANALYZE,),
    )


def _check(self, request):
    """``CHECK TABLE`` answers consistency, not per partition by name."""
    return _unspellable(
        self,
        request,
        "MariaDB has no per-partition CHECK; CHECK TABLE covers the table",
        (PartitionFallback.CHECK,),
    )


def _optimize(self, request):
    """``OPTIMIZE TABLE`` reclaims storage table-wide."""
    return _unspellable(
        self,
        request,
        "MariaDB has no per-partition OPTIMIZE; OPTIMIZE TABLE covers the table",
        (PartitionFallback.OPTIMIZE,),
    )


def _rebuild(self, request):
    """Rebuild by dropping and re-adding; no single REBUILD PARTITION."""
    return _unspellable(
        self,
        request,
        "MariaDB has no REBUILD PARTITION statement; drop and re-add the partition",
        (PartitionFallback.DETACH_ATTACH,),
    )


def _repair(self, request):
    """``REPAIR TABLE`` answers corrupt storage, not per partition by name."""
    return _unspellable(
        self,
        request,
        "MariaDB has no per-partition REPAIR; REPAIR TABLE covers the table",
        (PartitionFallback.REPAIR,),
    )


#: operation -> branch. A new ``PartitionOperation`` member with no entry here
#: is answered by the dispatcher with a refusal, never with silence.
_OPERATIONS = {
    PartitionOperation.BUILD: _build,
    PartitionOperation.ADD: _add,
    PartitionOperation.DROP: _drop,
    PartitionOperation.TRUNCATE: _truncate,
    PartitionOperation.DETACH: _detach,
    PartitionOperation.ATTACH: _attach,
    PartitionOperation.EXCHANGE: _exchange,
    PartitionOperation.SPLIT: _split,
    PartitionOperation.MERGE: _merge,
    PartitionOperation.COALESCE: _coalesce,
    PartitionOperation.REMOVE_PARTITIONING: _remove_partitioning,
    PartitionOperation.MOVE: _move,
    PartitionOperation.ANALYZE: _analyze,
    PartitionOperation.CHECK: _check,
    PartitionOperation.OPTIMIZE: _optimize,
    PartitionOperation.REBUILD: _rebuild,
    PartitionOperation.REPAIR: _repair,
    PartitionOperation.RETENTION: _retention,
    PartitionOperation.TABLE_DROP: _table_drop,
}


class MariaDBPartitionMaintenanceSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Answer every partition-maintenance operation MariaDB can express."""

    def suggest_partition_maintenance(self, request):
        """Dispatch on ``request.operation`` to the branch that spells it."""
        handler = _OPERATIONS.get(request.operation)
        if handler is None:
            return partition_refusal(
                request,
                f"{request.operation} is not a MariaDB partition operation",
            )
        return handler(self, request)
