# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_scheme_change_suggestion.py
"""MariaDB's answer to the partition-scheme change point.

The request carries frozen old/new ``PARTITION BY`` projections. Three cases
have an honest answer from the existing MariaDB nodes:

* partitioning is removed (new projection is absent) -> ``REMOVE PARTITIONING``;
* the projections are identical -> no action;
* a RANGE/LIST projection changes its definitions -> the existing add and
  cutoff-driven retention suggestions supply the statements.

A partition merely missing from the new projection is **not** an authorization
to discard its rows. ``DROP PARTITION`` discards all data in the named
partitions, so the no-cutoff case is explicit unsupported; removing a partition
requires an explicit retention cutoff or a data-preserving migration. The
scheme-change point carries neither authorization.

A HASH/KEY projection whose partition count shrinks reuses the existing
COALESCE suggestion. Adding partitioning to a table that has none, switching
between methods, and changing partition keys have no ``ALTER TABLE`` node on
this backend: they need a table rebuild that the expression layer does not
model, so the answer is explicit unsupported rather than an invented chain.

Semantics evidence (official grammar and manuals), also pinned in
:data:`NON_DESTRUCTIVE_EVIDENCE`:

* MariaDB Partitioning Overview, *Dropping Partitions*: DROP PARTITION drops
  partitions "and discard[s] all data within the specified partitions";
  *Removing Partitioning*: REMOVE PARTITIONING "removes all partitioning from
  the table, while leaving the data unaffected".
  https://mariadb.com/docs/server/server-usage/partitioning-tables/partitioning-overview.md
* MariaDB ALTER TABLE grammar lists ``ADD PARTITION``, ``COALESCE PARTITION``,
  ``DROP PARTITION`` and ``REMOVE PARTITIONING`` as distinct alter specs.
  https://mariadb.com/docs/server/reference/sql-statements/data-definition/alter/alter-table.md
* MySQL 8.0 Reference Manual, *ALTER TABLE Partition Operations*: for
  COALESCE PARTITION, "the data contained in the last number partitions is
  merged into the remaining partitions"; REMOVE PARTITIONING removes
  partitioning "without otherwise affecting the table or its data".
  https://dev.mysql.com/doc/refman/8.0/en/alter-table-partition-operations.html

A refusal names its mechanism in ``alternatives`` with a ``ChangePointFallback``
kind -- the closed vocabulary an operator-facing caller can act on -- and the
prose that named the concrete path stays in ``reason``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from ....expression import Column
from ....expression.statements import PartitionDefinitionExpression
from ....suggestion import (
    ChangePointFallback,
    ChangePointProperty,
    PartitionAddRequest,
    PartitionCoalesceRequest,
    PartitionRetentionRequest,
    PartitionSchemeChangeRequest,
    PartitionSchemeChangeSuggestion,
    PartitionStrategy,
)
from ..expression.operators.partition import (
    MariaDBRemovePartitioningExpression,
)
from ..expression.query_parts.partition import (
    MariaDBPartitionMaxValue,
    MariaDBPartitionValue,
)
from ._change_plan_common import (
    absent,
    canonical,
    params_of,
    refused,
    table_for,
    valued,
)
from ._common import (
    _HASH_WORDS,
    _RANGE_LIST_WORDS,
    _SUPPORTED,
    _MariaDBPartitionSuggestionBase,
    _word,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_PARTITION_SCHEME_CHANGE_REQUEST = PartitionSchemeChangeRequest()

#: The request facts this answer decides from. The live partition
#: declarations are accepted by the request but do not change the decision,
#: which reads the frozen projections.
_CONSUMED = (
    ChangePointProperty.TABLE_NAME,
    ChangePointProperty.OLD_PARTITION,
    ChangePointProperty.NEW_PARTITION,
)

#: Why an unnamed point cannot be answered.
NO_TABLE_REASON = (
    "The point names no table, so there is no ALTER TABLE target on which to "
    "change the partitioning scheme. Supply the target table name to get an "
    "answer."
)

#: Why partitioning cannot be removed here.
REMOVE_PARTITIONING_UNSUPPORTED_REASON = (
    "This dialect cannot spell REMOVE PARTITIONING, so a scheme that drops all "
    "partitioning has no action node to build. Rebuild the table without "
    "partitioning instead."
)

#: Why a projection cannot be read back into real partition definitions.
PROJECTION_UNSUPPORTED_REASON = (
    "This point's partition projection cannot be rebuilt into real partition "
    "definitions: a bound or a definition name is missing, so any chain built "
    "from it would invent grammar the caller never declared. Carry complete "
    "partition definitions to get an answer."
)

#: Why a HASH/KEY definition change is not an ADD/DROP chain.
HASH_DEFINITION_UNSUPPORTED_REASON = (
    "MariaDB has no ADD/DROP PARTITION for HASH/KEY schemes; changing their "
    "definitions needs a table rebuild rather than an in-place partition edit."
)

#: Why a partition chain the existing suggestions refuse stays refused.
PARTITION_CHAIN_UNSUPPORTED_REASON = (
    "The partition action this point needs is itself refused by the node that "
    "would build it, so no executable chain can be returned."
)

#: Why a COALESCE answer is unavailable.
COALESCE_UNSUPPORTED_REASON = (
    "This HASH/KEY change cannot be expressed as COALESCE PARTITION: the old "
    "and new partition counts are not both known, or the count does not shrink. "
    "Rebuild the table with the target partitioning instead."
)

#: Why a partition missing from the new scheme cannot be dropped here.
PARTITION_REMOVAL_UNSUPPORTED_REASON = (
    "A partition missing from the new projection is not a request to discard "
    "its rows. DROP PARTITION requires an explicit retention cutoff or a "
    "data-preserving migration; a scheme-change point does not carry that "
    "authorization."
)

#: Official semantics behind the non-destructive chains this answer may emit.
NON_DESTRUCTIVE_EVIDENCE = (
    "ADD PARTITION adds a partition definition to an existing table: "
    "https://mariadb.com/docs/server/server-usage/partitioning-tables/partitioning-overview.md",
    "COALESCE PARTITION reduces the HASH/KEY partition count; the data of the "
    "removed partitions is merged into the remaining ones: "
    "https://dev.mysql.com/doc/refman/8.0/en/alter-table-partition-operations.html",
    "REMOVE PARTITIONING removes all partitioning while leaving the data "
    "unaffected: "
    "https://mariadb.com/docs/server/server-usage/partitioning-tables/partitioning-overview.md",
)

#: Why adding partitioning to an existing table is unaddressable.
ADD_SCHEME_UNSUPPORTED_REASON = (
    "MariaDB's ADD PARTITION adds a partition to an existing scheme; there is "
    "no expression node for ALTER TABLE ... PARTITION BY, which is what "
    "partitioning an already-existing table would require. Rebuild the table "
    "with the target partitioning instead."
)

#: Why changing method or partition keys is unaddressable.
REBUILD_UNSUPPORTED_REASON = (
    "MariaDB cannot convert a partitioning scheme in place; changing the "
    "method or keys needs a table rebuild with no expression-node chain."
)


def _key_names(params: Dict[str, Any]) -> Tuple[str, ...]:
    keys = params.get("keys")
    if not isinstance(keys, (list, tuple)):
        return ()
    result = []
    for key in keys:
        key_params = params_of(key)
        if key_params is not None:
            name = key_params.get("name")
        elif isinstance(key, Column):
            name = key.name
        else:
            name = None
        if not isinstance(name, str) or not name.strip():
            return ()
        result.append(name)
    return tuple(result)


def _bound_values(raw: Any, dialect: Any) -> Optional[Tuple[Any, ...]]:
    """Rebuild partition boundary nodes from a frozen ``less_than``/``in_values``."""
    if raw is None:
        return None
    if not isinstance(raw, (list, tuple)):
        return None
    result = []
    for item in raw:
        if isinstance(item, (MariaDBPartitionValue, MariaDBPartitionMaxValue)):
            result.append(item)
            continue
        item_params = params_of(item)
        if item_params is None or "value" not in item_params:
            return None
        result.append(MariaDBPartitionValue(dialect, item_params["value"]))
    return tuple(result)


def _definitions(dialect: Any, params: Dict[str, Any]) -> Optional[Tuple[Any, ...]]:
    """Rebuild inline partition definitions, or ``None`` when not possible."""
    raw = params.get("definitions", params.get("partitions"))
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)):
        return None
    result = []
    for item in raw:
        if isinstance(item, PartitionDefinitionExpression):
            result.append(item)
            continue
        item_params = params_of(item)
        if item_params is None:
            return None
        name = item_params.get("name")
        if not isinstance(name, str) or not name.strip():
            return None
        less_than = _bound_values(item_params.get("less_than"), dialect)
        in_values = _bound_values(item_params.get("in_values"), dialect)
        if less_than is None or in_values is None:
            return None
        result.append(
            PartitionDefinitionExpression(
                dialect,
                name,
                less_than=less_than,
                in_values=in_values,
            )
        )
    return tuple(result)


def _count(params: Dict[str, Any]) -> Optional[int]:
    value = params.get("partitions_count", params.get("count"))
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


class MariaDBPartitionSchemeChangeSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Answer a partition-scheme change with real MariaDB partition nodes."""

    def suggest_partition_scheme_change(
        self,
        request: PartitionSchemeChangeRequest = _DEFAULT_PARTITION_SCHEME_CHANGE_REQUEST,
    ) -> PartitionSchemeChangeSuggestion:
        """Return the real statements this request can name, or a typed no-action.

        ``REMOVE PARTITIONING`` is safe here because it leaves rows unaffected.
        A partition missing from the new projection is not a delete request:
        without an explicit retention cutoff in the request, dropping it would
        discard rows nobody authorized, so the answer is explicit unsupported
        (see :data:`PARTITION_REMOVAL_UNSUPPORTED_REASON`). With a cutoff, the
        cutoff-driven retention rule supplies the DROP PARTITION statements.
        """
        table = table_for(self, request.table_name)
        if table is None:
            return refused(
                PartitionSchemeChangeSuggestion,
                request,
                reason=NO_TABLE_REASON,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )
        old = params_of(request.old_partition) if request.old_partition is not None else None
        new = params_of(request.new_partition) if request.new_partition is not None else None
        if old is None and new is None:
            return absent(
                PartitionSchemeChangeSuggestion,
                request,
                reason="the request declares no partitioning on either side",
                consumed=_CONSUMED,
            )
        if new is None:
            if not self.supports_remove_partitioning():
                return refused(
                    PartitionSchemeChangeSuggestion,
                    request,
                    reason=REMOVE_PARTITIONING_UNSUPPORTED_REASON,
                    alternatives=(ChangePointFallback.REBUILD,),
                )
            return valued(
                PartitionSchemeChangeSuggestion,
                request,
                (MariaDBRemovePartitioningExpression(self, table),),
                consumed=_CONSUMED,
            )
        if old is None:
            return refused(
                PartitionSchemeChangeSuggestion,
                request,
                reason=ADD_SCHEME_UNSUPPORTED_REASON,
                alternatives=(ChangePointFallback.REBUILD,),
            )

        word = _word(new.get("method"))
        if word not in _SUPPORTED or _word(old.get("method")) != word:
            return refused(
                PartitionSchemeChangeSuggestion,
                request,
                reason=REBUILD_UNSUPPORTED_REASON,
                alternatives=(ChangePointFallback.REBUILD,),
            )
        if _key_names(old) != _key_names(new):
            return refused(
                PartitionSchemeChangeSuggestion,
                request,
                reason=REBUILD_UNSUPPORTED_REASON,
                alternatives=(ChangePointFallback.REBUILD,),
            )
        if canonical(request.old_partition) == canonical(request.new_partition):
            return absent(
                PartitionSchemeChangeSuggestion,
                request,
                reason="the partitioning scheme is unchanged",
                consumed=_CONSUMED,
            )

        old_definitions = _definitions(self, old)
        new_definitions = _definitions(self, new)
        if old_definitions is None or new_definitions is None:
            return refused(
                PartitionSchemeChangeSuggestion,
                request,
                reason=PROJECTION_UNSUPPORTED_REASON,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )

        old_by_name = {definition.name: definition for definition in old_definitions}
        new_by_name = {definition.name: definition for definition in new_definitions}
        dropped_names = [name for name in old_by_name if name not in new_by_name]
        added_definitions = [new_by_name[name] for name in new_by_name if name not in old_by_name]
        if not dropped_names and not added_definitions:
            return self._count_change(request, old, new, word, table)
        if word not in _RANGE_LIST_WORDS:
            # MariaDB has no ADD/DROP PARTITION for HASH/KEY; folding them is
            # COALESCE, handled by the count path above.
            return refused(
                PartitionSchemeChangeSuggestion,
                request,
                reason=HASH_DEFINITION_UNSUPPORTED_REASON,
                alternatives=(ChangePointFallback.REBUILD,),
            )

        operations: List[Any] = []
        if dropped_names:
            cutoff = new.get("cutoff", old.get("cutoff"))
            if cutoff is None:
                # A scheme change names the target shape, not a retention
                # decision. Dropping the missing partitions here would discard
                # rows the request never authorized; removing a partition needs
                # an explicit cutoff or a data-preserving migration instead.
                return refused(
                    PartitionSchemeChangeSuggestion,
                    request,
                    reason=PARTITION_REMOVAL_UNSUPPORTED_REASON,
                    alternatives=(
                        ChangePointFallback.AUTHORISED_PLAN,
                        ChangePointFallback.MIGRATION,
                    ),
                )
            retained = self.suggest_partition_retention(
                PartitionRetentionRequest(
                    PartitionStrategy(word),
                    table=table,
                    definitions=old_definitions,
                    cutoff=cutoff,
                )
            )
            if not retained.is_actionable:
                return refused(
                    PartitionSchemeChangeSuggestion,
                    request,
                    reason=PARTITION_CHAIN_UNSUPPORTED_REASON
                    + " Run the retention suggestion directly with the same cutoff, "
                    "or migrate the partition's rows before dropping it.",
                    alternatives=(
                        ChangePointFallback.AUTHORISED_PLAN,
                        ChangePointFallback.MIGRATION,
                    ),
                )
            operations.extend(retained.operations)
        if added_definitions:
            added = self.suggest_partition_add(
                PartitionAddRequest(
                    PartitionStrategy(word), table=table, definitions=added_definitions
                )
            )
            if not added.is_actionable:
                return refused(
                    PartitionSchemeChangeSuggestion,
                    request,
                    reason=PARTITION_CHAIN_UNSUPPORTED_REASON
                    + " Run the add-partition suggestion directly.",
                    alternatives=(ChangePointFallback.OTHER_CLAUSE,),
                )
            operations.extend(added.operations)
        if not operations:
            return refused(
                PartitionSchemeChangeSuggestion,
                request,
                reason=PARTITION_CHAIN_UNSUPPORTED_REASON
                + " Rebuild the table with the target partitioning.",
                alternatives=(ChangePointFallback.REBUILD,),
            )
        return valued(PartitionSchemeChangeSuggestion, request, operations, consumed=_CONSUMED)

    def _count_change(
        self,
        request: PartitionSchemeChangeRequest,
        old: Dict[str, Any],
        new: Dict[str, Any],
        word: str,
        table: Any,
    ) -> PartitionSchemeChangeSuggestion:
        """Reuse COALESCE when a HASH/KEY scheme has fewer partitions."""
        old_count, new_count = _count(old), _count(new)
        if (
            word in _HASH_WORDS
            and old_count is not None
            and new_count is not None
            and new_count < old_count
        ):
            delta = old_count - new_count
            altered = self.suggest_partition_coalesce(
                PartitionCoalesceRequest(PartitionStrategy(word), table=table, count=delta)
            )
            if not altered.is_actionable:
                return refused(
                    PartitionSchemeChangeSuggestion,
                    request,
                    reason=PARTITION_CHAIN_UNSUPPORTED_REASON
                    + " Run the coalesce-partition operation directly.",
                    alternatives=(ChangePointFallback.OTHER_CLAUSE,),
                )
            return valued(
                PartitionSchemeChangeSuggestion,
                request,
                altered.operations,
                consumed=_CONSUMED,
            )
        return refused(
            PartitionSchemeChangeSuggestion,
            request,
            reason=COALESCE_UNSUPPORTED_REASON,
            alternatives=(ChangePointFallback.REBUILD,),
        )


__all__ = [
    "ADD_SCHEME_UNSUPPORTED_REASON",
    "COALESCE_UNSUPPORTED_REASON",
    "HASH_DEFINITION_UNSUPPORTED_REASON",
    "NON_DESTRUCTIVE_EVIDENCE",
    "NO_TABLE_REASON",
    "PARTITION_CHAIN_UNSUPPORTED_REASON",
    "PARTITION_REMOVAL_UNSUPPORTED_REASON",
    "PROJECTION_UNSUPPORTED_REASON",
    "REBUILD_UNSUPPORTED_REASON",
    "REMOVE_PARTITIONING_UNSUPPORTED_REASON",
    "MariaDBPartitionSchemeChangeSuggestionMixin",
]
