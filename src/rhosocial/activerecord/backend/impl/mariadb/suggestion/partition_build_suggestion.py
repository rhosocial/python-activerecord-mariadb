# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_build_suggestion.py
"""MariaDB's ``PARTITION BY`` clause suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionBuildRequest,
    PartitionBuildSuggestion,
    PartitionOperation,
    PartitionProperty,
    PartitionStrategy,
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
    _refused,
    _subpartition_clause,
    _valued,
    _word,
)

__all__ = ["MariaDBPartitionBuildSuggestionMixin"]


def _subpartition_problem(dialect, parent_word, specification, keys):
    """Return why a subpartition declaration cannot be formatted, if any."""
    if specification is None:
        return None
    if not dialect.supports_subpartitioning():
        return "subpartitioning is unavailable on this server"
    if parent_word not in _RANGE_LIST_WORDS:
        return "subpartitioning needs a RANGE or LIST parent"
    if _word(specification.strategy) not in _HASH_WORDS:
        return "MariaDB subpartitions must use HASH or KEY"
    if not keys:
        return "a subpartition clause needs at least one key column"
    count = specification.count
    if count is not None and (not isinstance(count, int) or isinstance(count, bool) or count <= 0):
        return "a subpartition count must be a positive integer"
    return None


class MariaDBPartitionBuildSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionBuildSuggestionSupport`` for MariaDB."""

    def suggest_partition_build(self, request: PartitionBuildRequest) -> PartitionBuildSuggestion:
        """Return the inline ``CREATE TABLE`` partition declaration."""
        word = _word(request.strategy)
        keys = _keys(self, request)
        definitions = _definitions(request)
        subpartition = request.subpartition
        sub_keys = _keys(self, subpartition) if subpartition is not None else ()
        sub_problem = _subpartition_problem(self, word, subpartition, sub_keys)
        supported = word in _SUPPORTED
        keyed = bool(keys) or word in (PartitionStrategy.KEY, PartitionStrategy.LINEAR_KEY)
        counted = (
            word not in _HASH_WORDS
            or request.count is None
            or (
                isinstance(request.count, int)
                and not isinstance(request.count, bool)
                and request.count > 0
            )
        )
        honoured = (
            ([PartitionProperty.STRATEGY] if supported else [])
            + ([PartitionProperty.KEYS] if keyed else [])
            + ([PartitionProperty.DEFINITIONS] if definitions else [])
            + ([PartitionProperty.COUNT] if word in _HASH_WORDS and counted else [])
            + (
                [PartitionProperty.SUBPARTITION]
                if subpartition is not None and sub_problem is None
                else []
            )
        )
        reasons = {
            PartitionProperty.STRATEGY: f"unsupported partition strategy: {word or 'none'}",
            PartitionProperty.KEYS: f"no partition key supplied for {word or 'this strategy'}",
            PartitionProperty.DEFINITIONS: "RANGE/LIST partitioning needs definitions",
            PartitionProperty.COUNT: "a partition count must be a positive integer",
            PartitionProperty.SUBPARTITION: sub_problem or "no subpartition was declared",
        }
        if not supported or not keyed or not counted or sub_problem is not None:
            return _refused(
                PartitionBuildSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        if word in _RANGE_LIST_WORDS and not definitions:
            return _refused(
                PartitionBuildSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        clause = _clause(
            self,
            word,
            keys,
            definitions,
            _count(request),
            subpartition_by=_subpartition_clause(self, subpartition, sub_keys),
        )
        if clause is None:  # pragma: no cover - the strategy gate above is exhaustive
            return _refused(
                PartitionBuildSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        return _valued(
            PartitionBuildSuggestion,
            request,
            (clause,),
            honoured=honoured,
            reasons=reasons,
        )
