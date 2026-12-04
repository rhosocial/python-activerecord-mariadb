# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_build_suggestion.py
"""MariaDB's partition build suggestion.

Suggests the inline ``CREATE TABLE`` ``PARTITION BY`` clause for a strategy.
MariaDB spells eight partition words; each one is a real expression node built
by the shared clause builder. An unsupported strategy answers explicit
``False``.
"""

from typing import TYPE_CHECKING

from ....suggestion import PartitionBuildSuggestion
from ._common import (
    _SUPPORTED,
    _clause,
    _count,
    _definitions,
    _keys,
    _properties,
    _MariaDBPartitionSuggestionBase,
    _word,
)

if TYPE_CHECKING:  # pragma: no cover
    from ....expression.statements import PartitionByClause


class MariaDBPartitionBuildSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Suggest the inline ``CREATE TABLE`` partition clause."""

    def suggest_partition_build(
        self, strategy: "PartitionByClause", plan: object
    ) -> PartitionBuildSuggestion:
        """Suggest the inline ``CREATE TABLE`` partition clause for ``strategy``."""
        word = _word(strategy)
        keys = _keys(self, plan)
        definitions = _definitions(plan)
        supported = word in _SUPPORTED
        keys_ok = bool(keys) or word in ("KEY", "LINEAR KEY")
        reports = _properties(
            ("strategy", "keys", "definitions"),
            (["strategy"] if supported else [])
            + (["keys"] if keys_ok else [])
            + (["definitions"] if definitions else []),
            {
                "strategy": f"unsupported partition strategy: {word or 'none'}",
                "keys": f"no partition key supplied for {word}",
                "definitions": f"no partition definitions supplied for {word}",
            },
        )
        if not supported:
            return PartitionBuildSuggestion(
                False,
                reason=f"unsupported partition strategy: {word or 'none'}",
                property_reports=reports,
            )
        if not keys and word not in ("KEY", "LINEAR KEY"):
            # HASH/RANGE/LIST need a key from the caller. Inventing one would
            # declare a partition on a column nobody asked for.
            return PartitionBuildSuggestion(
                False,
                reason=f"no partition key supplied for {word}",
                property_reports=reports,
            )
        clause = _clause(self, word, keys, definitions, _count(plan))
        if clause is None:
            return PartitionBuildSuggestion(
                False,
                reason=f"cannot build a {word} clause",
                property_reports=reports,
            )
        return PartitionBuildSuggestion((clause,), property_reports=reports)
