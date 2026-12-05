# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_build_suggestion.py
"""MariaDB's partition build suggestion.

Suggests the inline ``CREATE TABLE`` ``PARTITION BY`` clause for a request's
strategy. MariaDB spells eight partition words; each one is a real expression
node built by the shared clause builder. An unsupported strategy answers
explicit ``False``.

A RANGE/LIST request may additionally carry a ``subpartition`` declaration; the
backend's own ``SUBPARTITION BY`` node is then appended to the parent clause.
The gates are MariaDB's grammar and its capability probe: only a RANGE/LIST
parent has a ``SUBPARTITION BY`` slot, only a server that reports
subpartitioning can take one, and the declaration must name at least one key
(the node renders the whole column list). A request that asks for
subpartitioning without one of those answers explicit ``False`` rather than a
node the dialect would reject.
"""

from typing import Any, Optional

from ....suggestion import (
    PartitionBuildSuggestion,
    PartitionProperty,
    PartitionRequest,
    PartitionStrategy,
    partition_property_reports,
)
from ._common import (
    _HASH_WORDS,
    _RANGE_LIST_WORDS,
    _SUPPORTED,
    _clause,
    _count,
    _definitions,
    _keys,
    _MariaDBPartitionSuggestionBase,
    _subpartition_clause,
    _word,
)


def _subpartition_refusal(
    dialect: Any, word: Optional[str], spec: Any, keys: tuple
) -> Optional[str]:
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
    if not getattr(dialect, "supports_subpartitioning", lambda: True)():
        return "this server does not support subpartitioning"
    if not keys:
        return "a subpartition clause needs at least one key column"
    return None


class MariaDBPartitionBuildSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the inline ``CREATE TABLE`` partition clause."""

    def suggest_partition_build(self, request: PartitionRequest) -> PartitionBuildSuggestion:
        """Suggest the inline ``CREATE TABLE`` partition clause for the request."""
        word = _word(request.strategy)
        keys = _keys(self, request)
        definitions = _definitions(request)
        subpartition = getattr(request, "subpartition", None)
        sub_keys = _keys(self, subpartition) if subpartition is not None else ()
        sub_refusal = _subpartition_refusal(self, word, subpartition, sub_keys)
        supported = word in _SUPPORTED
        keys_ok = bool(keys) or word in (PartitionStrategy.KEY, PartitionStrategy.LINEAR_KEY)
        reports = partition_property_reports(
            request.requested,
            ([PartitionProperty.STRATEGY] if supported else [])
            + ([PartitionProperty.KEYS] if keys_ok else [])
            + ([PartitionProperty.DEFINITIONS] if definitions else [])
            + ([PartitionProperty.COUNT] if word in _HASH_WORDS else [])
            + (
                [PartitionProperty.SUBPARTITION]
                if sub_refusal is None and subpartition is not None
                else []
            ),
            {
                PartitionProperty.STRATEGY: f"unsupported partition strategy: {word or 'none'}",
                PartitionProperty.KEYS: f"no partition key supplied for {word}",
                PartitionProperty.DEFINITIONS: f"no partition definitions supplied for {word}",
                PartitionProperty.SUBPARTITION: sub_refusal
                or "the request declares no subpartition",
            },
        )
        if not supported:
            return PartitionBuildSuggestion(
                False,
                reason=f"unsupported partition strategy: {word or 'none'}",
                property_reports=reports,
            )
        if not keys and word not in (PartitionStrategy.KEY, PartitionStrategy.LINEAR_KEY):
            # HASH/RANGE/LIST need a key from the caller. Inventing one would
            # declare a partition on a column nobody asked for.
            return PartitionBuildSuggestion(
                False,
                reason=f"no partition key supplied for {word}",
                property_reports=reports,
            )
        if subpartition is not None and sub_refusal is not None:
            return PartitionBuildSuggestion(
                False,
                reason=sub_refusal,
                property_reports=reports,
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
            return PartitionBuildSuggestion(
                False,
                reason=f"cannot build a {word} clause",
                property_reports=reports,
            )
        return PartitionBuildSuggestion((clause,), property_reports=reports)
