# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/table_reshape_suggestion.py
"""MariaDB's answers for the three table-reshape decision points.

MariaDB's default route is a shadow table: the caller declares the target
structure (or leaves it unchanged), the backend spells the staging
``CREATE TABLE``, the rows move by ``INSERT ... SELECT`` (the batches stay with
the ActiveRecord layer), and the names swap in one atomic ``RENAME TABLE``.  The
only native spellings MariaDB has are in-place ``ALTER TABLE`` actions, and a
reshape request does not carry a renderable ALTER chain, so a native request is
refused rather than approximated.

A shadow answer carries one ``TableSwapSuggestion`` per target table and one
``DataCopySuggestion`` per source/target pair, so a split or a merge reports
every child rather than one summary.  A replace moves the old table to its
backup and the staging table to the final name; a split branch or a merged
target is new, so its swap is the single ``RENAME TABLE staging TO final`` pair.
The old source tables stay in place until the caller completes cleanup.

Dependent objects are never claimed to follow by themselves.  When the caller
enumerates dependents the answer is an explicit block: this backend cannot
certify or recreate views, triggers, routines and grants from the facts a
reshape request carries, so the caller needs an authorised plan.

All three methods return values only, never SQL text and never a callback.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Optional, Tuple

from ....expression import BaseExpression
from ....expression.objects import Table
from ....expression.statements import (
    ColumnConstraint,
    ColumnPrimaryKeyConstraint,
    CreateTableLikeStatement,
    CreateTableStatement,
    PartitionDefinitionExpression,
    TablePrimaryKeyConstraint,
)
from ....suggestion import (
    ChangePointFallback,
    DataCopyRequest,
    DataCopyRoute,
    DataCopySuggestion,
    DependentsPolicy,
    IdentityPolicy,
    ReshapeMode,
    ReshapeRoute,
    ReshapeStep,
    ReshapeStepRole,
    ReshapeStrategy,
    SuggestionAnswerStatus,
    SuggestionValueState,
    SwapStrategy,
    TableReshapeSuggestion,
    TableSwapRequest,
    TableSwapSuggestion,
    suggestion_property_reports,
)
from ..expression.operators.partition import MariaDBExchangePartitionStatement
from ..expression.statements.rename_table import MariaDBRenameTableStatement

if TYPE_CHECKING:  # pragma: no cover
    from ....suggestion import TableReshapeRequest

__all__ = ["MariaDBTableReshapeSuggestionMixin"]


class MariaDBTableReshapeSuggestionMixin:
    """Answer the three table-reshape protocols with MariaDB's own spellings."""

    def suggest_table_reshape(self, request: "TableReshapeRequest") -> TableReshapeSuggestion:
        """Answer a reshape, split or merge with a shadow or an explicit refusal."""
        mode = request.mode
        split_or_merge = mode in (ReshapeMode.SPLIT, ReshapeMode.MERGE)
        route = ReshapeRoute.SPLIT_MERGE if split_or_merge else ReshapeRoute.SHADOW
        requested = tuple(str(item) for item in request.requested)
        dependents_policy = DependentsPolicy.UNKNOWN
        refusal: Optional[
            Tuple[ReshapeRoute, DependentsPolicy, str, Tuple[ChangePointFallback, ...]]
        ] = None

        source_tables = []
        for item in request.sources:
            if isinstance(item, Table):
                source_tables.append(item)
            elif isinstance(item, str) and item.strip():
                source_tables.append(Table(self, item))
            else:
                source_tables.append(None)
        target_tables = []
        for item in request.targets:
            if isinstance(item, Table):
                target_tables.append(item)
            elif isinstance(item, str) and item.strip():
                target_tables.append(Table(self, item))
            else:
                target_tables.append(None)
        if any(table is None for table in source_tables + target_tables):
            refusal = (
                route,
                dependents_policy,
                "every source and target must be an expression Table reference",
                (ChangePointFallback.SUPPLY_DECLARATION,),
            )
        elif request.online:
            refusal = (
                route,
                dependents_policy,
                "an online reshape is not implemented; the shadow route requires a "
                "quiescent source so the copy sees one consistent table",
                (ChangePointFallback.MIGRATION,),
            )
        elif request.dependents:
            dependents_policy = DependentsPolicy.BLOCK
            refusal = (
                route,
                dependents_policy,
                "the request enumerates dependent objects, and MariaDB's rename cannot "
                "certify or recreate views, triggers, routines and grants from these "
                "facts; a dependent-aware plan must be authorised before the swap runs",
                (
                    ChangePointFallback.AUTHORISED_PLAN,
                    ChangePointFallback.MIGRATION,
                ),
            )
        elif request.strategy is ReshapeStrategy.NATIVE:
            route = ReshapeRoute.NATIVE
            refusal = (
                route,
                dependents_policy,
                "MariaDB's only native table-level spellings are the in-place ALTER "
                "TABLE actions, and this request carries no renderable ALTER chain; "
                "supply one as a complete NativeRebuildPlan or use the shadow route",
                (
                    ChangePointFallback.MIGRATION,
                    ChangePointFallback.AUTHORISED_PLAN,
                ),
            )
        elif mode is ReshapeMode.SPLIT and request.target_partition is not None:
            refusal = (
                route,
                dependents_policy,
                "a split has one partition declaration per target; put the partition on "
                "each target declaration instead of one request-wide value",
                (ChangePointFallback.SUPPLY_DECLARATION,),
            )
        elif not request.staging_names:
            refusal = (
                route,
                dependents_policy,
                "the shadow route needs one staging name per target",
                (ChangePointFallback.SUPPLY_FIELD,),
            )
        elif len(request.staging_names) != len(target_tables):
            refusal = (
                route,
                dependents_policy,
                "staging_names must match the target count",
                (ChangePointFallback.SUPPLY_FIELD,),
            )
        elif mode is ReshapeMode.RESHAPE and not request.backup_names:
            refusal = (
                route,
                dependents_policy,
                "a replace needs a backup name for the source it renames",
                (ChangePointFallback.SUPPLY_FIELD,),
            )
        elif mode is ReshapeMode.RESHAPE and len(request.backup_names) != len(source_tables):
            refusal = (
                route,
                dependents_policy,
                "backup_names must match the source count",
                (ChangePointFallback.SUPPLY_FIELD,),
            )
        elif mode is ReshapeMode.MERGE and not request.target_declarations:
            refusal = (
                route,
                dependents_policy,
                "a merge combines several source structures, so it needs the target's "
                "own CREATE TABLE declaration; a carried-forward structure would "
                "silently pick one source",
                (ChangePointFallback.SUPPLY_DECLARATION,),
            )
        elif (
            mode is ReshapeMode.RESHAPE
            and request.target_partition is not None
            and (not request.target_declarations)
        ):
            refusal = (
                route,
                dependents_policy,
                "attaching a partition needs the target's declared structure; no "
                "target declaration was supplied",
                (ChangePointFallback.SUPPLY_DECLARATION,),
            )
        elif request.target_declarations and not all(
            isinstance(declaration, CreateTableStatement)
            for declaration in request.target_declarations
        ):
            refusal = (
                route,
                dependents_policy,
                "target_declarations must be full CREATE TABLE expressions; one entry "
                "is not a renderable statement",
                (ChangePointFallback.SUPPLY_DECLARATION,),
            )
        elif len(request.target_declarations) not in (0, len(target_tables)):
            refusal = (
                route,
                dependents_policy,
                "target_declarations must match the target count",
                (ChangePointFallback.SUPPLY_DECLARATION,),
            )
        elif mode is ReshapeMode.SPLIT and (
            not request.split_rules
            or len(request.split_rules) != len(target_tables)
            or any(rule is None for rule in request.split_rules)
        ):
            refusal = (
                route,
                dependents_policy,
                "a split needs one non-empty split rule per target; without it every "
                "target would receive the whole source",
                (ChangePointFallback.SUPPLY_DECLARATION,),
            )

        if refusal is not None:
            refused_route, refused_policy, reason, alternatives = refusal
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=mode,
                route=refused_route,
                dependents_policy=refused_policy,
                reason=reason,
                alternatives=alternatives,
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        staging_tables = []
        target_creates: list = []
        create_statements = []
        steps = []
        for index, target in enumerate(target_tables):
            staging = Table(
                self,
                request.staging_names[index],
                catalog_name=target.catalog_name,
                schema_name=target.schema_name,
            )
            staging_tables.append(staging)
            declaration = (
                request.target_declarations[index] if request.target_declarations else None
            )
            if declaration is None:
                target_creates.append(None)
                staging_create = CreateTableLikeStatement(self, staging, source_tables[0])
            else:
                if declaration.temporary or declaration.tablespace or declaration.inherits:
                    reason = (
                        "a shadow staging table must be a permanent, non-inheriting "
                        "table; the target declaration carries TEMPORARY, TABLESPACE "
                        "or INHERITS"
                    )
                    return TableReshapeSuggestion(
                        status=SuggestionAnswerStatus.REFUSED,
                        state=SuggestionValueState.ABSENT,
                        mode=mode,
                        route=route,
                        dependents_policy=dependents_policy,
                        reason=reason,
                        alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                        property_reports=suggestion_property_reports(
                            requested, (), {name: reason for name in requested}
                        ),
                    )
                target_creates.append(declaration)
                staging_create = CreateTableStatement(
                    self,
                    staging,
                    list(declaration.columns),
                    list(declaration.indexes),
                    list(declaration.table_constraints),
                    temporary=False,
                    if_not_exists=False,
                    storage_options=declaration.storage_options,
                    partition=(
                        request.target_partition
                        if request.target_partition is not None
                        else declaration.partition
                    ),
                    table_options=declaration.table_options,
                )
            create_statements.append(staging_create)
            steps.append(
                ReshapeStep(
                    ReshapeStepRole.CREATE_STAGING,
                    staging_create,
                    request.staging_names[index],
                )
            )

        if mode is ReshapeMode.SPLIT:
            pairings = [
                (
                    0,
                    target_index,
                    request.split_rules[target_index],
                    request.column_mappings[target_index] if request.column_mappings else (),
                )
                for target_index in range(len(target_tables))
            ]
        elif mode is ReshapeMode.MERGE:
            mapping = request.column_mappings[0] if request.column_mappings else ()
            pairings = [
                (
                    source_index,
                    0,
                    (
                        request.merge_rules[source_index]
                        if request.merge_rules
                        and isinstance(request.merge_rules[source_index], BaseExpression)
                        else None
                    ),
                    mapping,
                )
                for source_index in range(len(source_tables))
            ]
        else:
            mapping = request.column_mappings[0] if request.column_mappings else ()
            pairings = [(0, 0, None, mapping)]

        copies = []
        for source_index, target_index, source_filter, mapping in pairings:
            if mapping:
                chunk_key = (mapping[0][0],)
            elif target_creates[target_index] is not None:
                target_create = target_creates[target_index]
                chunk_key = ()
                for column in target_create.columns:
                    if any(
                        isinstance(item, ColumnConstraint)
                        and isinstance(item.branch, ColumnPrimaryKeyConstraint)
                        for item in column.constraints
                    ):
                        chunk_key = (column.name,)
                        break
                if not chunk_key:
                    for constraint in target_create.table_constraints:
                        if not isinstance(constraint, TablePrimaryKeyConstraint):
                            continue
                        chunk_key = tuple(
                            name
                            for name in constraint.columns
                            if isinstance(name, str) and name
                        )
                        if chunk_key:
                            break
                if not chunk_key and target_create.columns:
                    chunk_key = (target_create.columns[0].name,)
            else:
                chunk_key = ()
            if not chunk_key:
                reason = (
                    "the copy needs a chunk key, and the request supplies no column "
                    "mapping and no declared primary key to derive one from"
                )
                return TableReshapeSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    mode=mode,
                    route=route,
                    dependents_policy=dependents_policy,
                    reason=reason,
                    alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                    property_reports=suggestion_property_reports(
                        requested, (), {name: reason for name in requested}
                    ),
                )
            copy_answer = self.suggest_data_copy(
                DataCopyRequest(
                    source=source_tables[source_index],
                    target=staging_tables[target_index],
                    columns=mapping,
                    chunk_key=chunk_key,
                    batch_size=None,
                    order_key=chunk_key,
                    source_filter=source_filter,
                    target_partition=None,
                    online=False,
                    preserve_identity=True,
                )
            )
            if not copy_answer.is_actionable:
                reason = (
                    "the copy point refused the shadow copy: "
                    f"{copy_answer.reason or 'no executable copy route'}"
                )
                return TableReshapeSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    mode=mode,
                    route=route,
                    dependents_policy=dependents_policy,
                    reason=reason,
                    alternatives=(ChangePointFallback.MIGRATION,),
                    property_reports=suggestion_property_reports(
                        requested, (), {name: reason for name in requested}
                    ),
                )
            copies.append(copy_answer)

        backup_statements = []
        backup_rollbacks = []
        backup_steps = []
        if mode is not ReshapeMode.RESHAPE:
            for position, source in enumerate(source_tables):
                if position >= len(request.backup_names):
                    continue
                backup = Table(
                    self,
                    request.backup_names[position],
                    catalog_name=source.catalog_name,
                    schema_name=source.schema_name,
                )
                statement = MariaDBRenameTableStatement(self, [(source, backup)])
                backup_statements.append(statement)
                backup_rollbacks.append(
                    MariaDBRenameTableStatement(self, [(backup, source)])
                )
                backup_steps.append(
                    ReshapeStep(ReshapeStepRole.SWAP_BEFORE, statement, source.name)
                )

        swaps = []
        if mode is ReshapeMode.RESHAPE:
            swap_requests = (
                TableSwapRequest(
                    staging_name=request.staging_names[0],
                    final_name=target_tables[0].name,
                    table=source_tables[0],
                    backup_name=request.backup_names[0],
                ),
            )
        elif mode is ReshapeMode.SPLIT:
            swap_requests = tuple(
                TableSwapRequest(
                    staging_name=request.staging_names[index],
                    final_name=target.name,
                )
                for index, target in enumerate(target_tables)
            )
        else:
            swap_requests = (
                TableSwapRequest(
                    staging_name=request.staging_names[0],
                    final_name=target_tables[0].name,
                ),
            )
        for swap_request in swap_requests:
            swap_answer = self.suggest_table_swap(swap_request)
            if not swap_answer.is_actionable:
                reason = (
                    "the swap point refused the shadow swap: "
                    f"{swap_answer.reason or 'no executable rename route'}"
                )
                return TableReshapeSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    mode=mode,
                    route=route,
                    dependents_policy=dependents_policy,
                    reason=reason,
                    alternatives=(ChangePointFallback.MIGRATION,),
                    property_reports=suggestion_property_reports(
                        requested, (), {name: reason for name in requested}
                    ),
                )
            if backup_statements and not swaps:
                swap_answer = replace(
                    swap_answer,
                    steps=tuple(backup_steps) + swap_answer.steps,
                    statements=tuple(backup_statements) + swap_answer.statements,
                    rollback_statements=swap_answer.rollback_statements
                    + tuple(reversed(backup_rollbacks)),
                )
            swaps.append(swap_answer)

        swap_statements = []
        rollback_statements = []
        for swap in swaps:
            swap_statements.extend(swap.statements)
            rollback_statements.extend(swap.rollback_statements)
            steps.extend(swap.steps)

        honoured = ["route", "swap", "copy", "identity"]
        return TableReshapeSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            mode=mode,
            route=route,
            swaps=tuple(swaps),
            copies=tuple(copies),
            steps=tuple(steps),
            statements=tuple(create_statements) + tuple(swap_statements),
            window="0",
            rollback_statements=tuple(rollback_statements),
            requires_quiesce=True,
            requires_data=True,
            dependents_policy=dependents_policy,
            property_reports=suggestion_property_reports(
                requested,
                honoured,
                {
                    "native": ("MariaDB has no native table-level rebuild for this request"),
                    "dependents": (
                        "the request names no dependent objects; this backend cannot "
                        "certify what a rename leaves behind"
                    ),
                    "validation": (
                        "a shadow reshape reports no validation statements; the "
                        "caller's data stage owns them"
                    ),
                },
            ),
        )

    def suggest_table_swap(self, request: "TableSwapRequest") -> TableSwapSuggestion:
        """Answer both MariaDB swap forms: a replace and a new final name."""
        if request.table is not None and not isinstance(request.table, Table):
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason="the replace form needs the old table as an expression Table reference",
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if not self.supports_rename_table():
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason="this MariaDB version does not accept RENAME TABLE",
                alternatives=(ChangePointFallback.MIGRATION,),
            )
        if request.table is not None and not self.supports_multi_table_rename():
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=(
                    "this MariaDB version does not accept the atomic multi-pair "
                    "RENAME TABLE a replace needs"
                ),
                alternatives=(ChangePointFallback.MIGRATION,),
            )

        if request.table is None:
            final_name = request.final_name or ""
            if not final_name:
                return TableSwapSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    strategy=SwapStrategy.UNSUPPORTED,
                    reason="the new-name swap form needs the final table name",
                    alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                )
            if request.staging_name == final_name:
                return TableSwapSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    strategy=SwapStrategy.UNSUPPORTED,
                    reason="the staging and final names must be distinct",
                    alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                )
            staging = Table(self, request.staging_name)
            final = Table(self, final_name)
            statement = MariaDBRenameTableStatement(self, [(staging, final)])
            rollback = MariaDBRenameTableStatement(self, [(final, staging)])
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.SATISFIED,
                state=SuggestionValueState.VALUED,
                strategy=SwapStrategy.ATOMIC_MULTI_RENAME,
                atomic=True,
                window="0",
                steps=(ReshapeStep(ReshapeStepRole.SWAP_AFTER, statement, final_name),),
                statements=(statement,),
                rollback_statements=(rollback,),
            )

        old_table = request.table
        final_name = request.final_name or old_table.name
        backup_name = request.backup_name or ""
        if (
            request.staging_name in (old_table.name, final_name, backup_name)
            or backup_name in (old_table.name, final_name)
            or not backup_name
        ):
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=(
                    "the old, staging, final and backup names must be distinct before "
                    "one RENAME TABLE can move two pairs"
                ),
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )
        staging = Table(
            self,
            request.staging_name,
            catalog_name=old_table.catalog_name,
            schema_name=old_table.schema_name,
        )
        backup = Table(
            self,
            backup_name,
            catalog_name=old_table.catalog_name,
            schema_name=old_table.schema_name,
        )
        final = Table(
            self,
            final_name,
            catalog_name=old_table.catalog_name,
            schema_name=old_table.schema_name,
        )
        statement = MariaDBRenameTableStatement(self, [(old_table, backup), (staging, final)])
        rollback = MariaDBRenameTableStatement(self, [(final, staging), (backup, old_table)])
        return TableSwapSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            strategy=SwapStrategy.ATOMIC_MULTI_RENAME,
            atomic=True,
            window="0",
            steps=(ReshapeStep(ReshapeStepRole.SWAP_AFTER, statement, final_name),),
            statements=(statement,),
            rollback_statements=(rollback,),
        )

    def suggest_data_copy(self, request: "DataCopyRequest") -> DataCopySuggestion:
        """Answer with batches for a plain copy, or an exchange with concrete SQL."""
        source = request.source if isinstance(request.source, Table) else None
        if source is None and isinstance(request.source, str) and request.source.strip():
            source = Table(self, request.source)
        target = request.target if isinstance(request.target, Table) else None
        if target is None and isinstance(request.target, str) and request.target.strip():
            target = Table(self, request.target)
        if source is None or target is None:
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                route=DataCopyRoute.UNSUPPORTED,
                reason="a copy needs both source and target as expression Table references",
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if request.online:
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                route=DataCopyRoute.UNSUPPORTED,
                reason=(
                    "an online copy is not implemented; the shadow copy must read one "
                    "quiescent source"
                ),
                alternatives=(ChangePointFallback.MIGRATION,),
            )

        if request.target_partition is not None:
            target_partition = request.target_partition
            if isinstance(target_partition, str):
                partition = target_partition
            elif isinstance(target_partition, PartitionDefinitionExpression):
                partition = target_partition.name
            else:
                partition = None
            if not isinstance(partition, str) or not partition.strip():
                return DataCopySuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    route=DataCopyRoute.UNSUPPORTED,
                    reason=(
                        "the target partition must be a concrete partition name; the "
                        "request supplied no name this backend can spell"
                    ),
                    alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                )
            if request.columns and any(
                source_name != target_name for source_name, target_name in request.columns
            ):
                return DataCopySuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    route=DataCopyRoute.UNSUPPORTED,
                    reason=(
                        "partition exchange needs structurally identical tables, but the "
                        "request renames columns; use the insert-select route instead"
                    ),
                    alternatives=(ChangePointFallback.MIGRATION,),
                )
            if not self.supports_exchange_partition():
                return DataCopySuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    route=DataCopyRoute.UNSUPPORTED,
                    reason="this MariaDB version does not accept EXCHANGE PARTITION",
                    alternatives=(ChangePointFallback.MIGRATION,),
                )
            exchange = MariaDBExchangePartitionStatement(self, target, partition, source)
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.SATISFIED,
                state=SuggestionValueState.VALUED,
                route=DataCopyRoute.PARTITION_EXCHANGE,
                identity_policy=IdentityPolicy.PRESERVE,
                copy_statements=(exchange,),
                requires_quiesce=True,
                requires_data=True,
            )

        if request.chunk_key:
            chunk_key = request.chunk_key
        elif request.columns:
            chunk_key = (request.columns[0][0],)
        else:
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                route=DataCopyRoute.UNSUPPORTED,
                reason=(
                    "an insert-select copy needs a chunk key; the request named neither "
                    "a chunk key nor a column mapping"
                ),
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )
        order_key = request.order_key or chunk_key
        return DataCopySuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            route=DataCopyRoute.INSERT_SELECT,
            chunk_key=chunk_key,
            batch_limit=request.batch_size,
            order_key=order_key,
            source_filter=(
                request.source_filter
                if isinstance(request.source_filter, BaseExpression)
                else None
            ),
            identity_policy=(
                IdentityPolicy.PRESERVE if request.preserve_identity else IdentityPolicy.RESET
            ),
            copy_statements=(),
            requires_quiesce=True,
            requires_data=True,
        )
