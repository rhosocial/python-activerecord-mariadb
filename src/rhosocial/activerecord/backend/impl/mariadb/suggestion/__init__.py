# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/__init__.py
"""MariaDB's concrete backend-suggestion implementations.

Suggestion value classes live in core. This package contains only MariaDB's
protocol implementations; each partition operation has its own module and
mixin so protocol presence describes exactly which operations this dialect
answers.
"""

from .batch_limits_suggestion import MariaDBBatchLimitsSuggestionMixin
from .column_reorder_suggestion import MariaDBColumnReorderSuggestionMixin
from .column_type_suggestion import MariaDBColumnTypeSuggestionMixin
from .create_table_layout_suggestion import MariaDBCreateTableLayoutSuggestionMixin
from .create_table_suggestion import MariaDBCreateTableSuggestionMixin
from .drop_table_suggestion import MariaDBDropTableSuggestionMixin
from .alter_column_suggestion import MariaDBAlterColumnSuggestionMixin
from .alter_comment_suggestion import MariaDBAlterCommentSuggestionMixin
from .alter_constraint_suggestion import MariaDBAlterConstraintSuggestionMixin
from .alter_index_suggestion import MariaDBAlterIndexSuggestionMixin
from .alter_sequence_suggestion import MariaDBAlterSequenceSuggestionMixin
from .alter_table_level_suggestion import MariaDBAlterTableLevelSuggestionMixin
from .alter_table_suggestion import MariaDBAlterTableSuggestionMixin
from .data_adapter_suggestion import MariaDBDataAdapterSuggestionMixin
from .data_type_suggestion import MariaDBDataTypeSuggestionMixin
from .data_type_suggestions import MARIADB_DATA_TYPE_SUGGESTIONS, MariaDBDataTypeSuggestionsMixin
from .dml_returning_suggestion import MariaDBDMLReturningSuggestionMixin
from .explain_format_suggestion import MariaDBExplainFormatSuggestionMixin
from .function_suggestion import MariaDBFunctionSuggestionMixin
from .generated_key_suggestion import MariaDBGeneratedKeySuggestionMixin
from .index_suggestion import MariaDBIndexSuggestionMixin
from .partition_add_suggestion import MariaDBPartitionAddSuggestionMixin
from .partition_analyze_suggestion import MariaDBPartitionAnalyzeSuggestionMixin
from .partition_attach_suggestion import MariaDBPartitionAttachSuggestionMixin
from .partition_build_suggestion import MariaDBPartitionBuildSuggestionMixin
from .partition_check_suggestion import MariaDBPartitionCheckSuggestionMixin
from .partition_coalesce_suggestion import MariaDBPartitionCoalesceSuggestionMixin
from .partition_detach_suggestion import MariaDBPartitionDetachSuggestionMixin
from .partition_drop_suggestion import MariaDBPartitionDropSuggestionMixin
from .partition_exchange_suggestion import MariaDBPartitionExchangeSuggestionMixin
from .partition_move_suggestion import MariaDBPartitionMoveSuggestionMixin
from .partition_optimize_suggestion import MariaDBPartitionOptimizeSuggestionMixin
from .partition_rebuild_suggestion import MariaDBPartitionRebuildSuggestionMixin
from .partition_remove_partitioning_suggestion import (
    MariaDBPartitionRemovePartitioningSuggestionMixin,
)
from .partition_repair_suggestion import MariaDBPartitionRepairSuggestionMixin
from .partition_retention_suggestion import MariaDBPartitionRetentionSuggestionMixin
from .partition_scheme_change_suggestion import MariaDBPartitionSchemeChangeSuggestionMixin
from .partition_split_suggestion import MariaDBPartitionSplitSuggestionMixin
from .partition_sub_merge_suggestion import MariaDBPartitionSubMergeSuggestionMixin
from .partition_sub_split_suggestion import MariaDBPartitionSubSplitSuggestionMixin
from .partition_table_drop_suggestion import MariaDBPartitionTableDropSuggestionMixin
from .partition_truncate_suggestion import MariaDBPartitionTruncateSuggestionMixin
from .specific_column_type_suggestion import MariaDBSpecificColumnTypeSuggestionMixin
from .specific_data_adapter_suggestion import MariaDBSpecificDataAdapterSuggestionMixin
from .specific_data_type_suggestion import MariaDBSpecificDataTypeSuggestionMixin
from .storage_engine_suggestion import MariaDBStorageEngineSuggestionMixin
from .string_concatenation_suggestion import MariaDBStringConcatenationSuggestionMixin
from .substitute_type_suggestion import MariaDBSubstituteTypeSuggestionMixin
from .table_constraint_change_suggestion import MariaDBTableConstraintChangeSuggestionMixin
from .table_index_change_suggestion import MariaDBTableIndexChangeSuggestionMixin
from .table_reshape_suggestion import MariaDBTableReshapeSuggestionMixin
from .text_encoding_suggestion import MariaDBTextEncodingSuggestionMixin

__all__ = [
    "MARIADB_DATA_TYPE_SUGGESTIONS",
    "MariaDBBatchLimitsSuggestionMixin",
    "MariaDBColumnReorderSuggestionMixin",
    "MariaDBColumnTypeSuggestionMixin",
    "MariaDBCreateTableLayoutSuggestionMixin",
    "MariaDBCreateTableSuggestionMixin",
    "MariaDBDropTableSuggestionMixin",
    "MariaDBAlterColumnSuggestionMixin",
    "MariaDBAlterCommentSuggestionMixin",
    "MariaDBAlterConstraintSuggestionMixin",
    "MariaDBAlterIndexSuggestionMixin",
    "MariaDBAlterSequenceSuggestionMixin",
    "MariaDBAlterTableLevelSuggestionMixin",
    "MariaDBAlterTableSuggestionMixin",
    "MariaDBDataAdapterSuggestionMixin",
    "MariaDBDataTypeSuggestionMixin",
    "MariaDBDataTypeSuggestionsMixin",
    "MariaDBDMLReturningSuggestionMixin",
    "MariaDBExplainFormatSuggestionMixin",
    "MariaDBFunctionSuggestionMixin",
    "MariaDBGeneratedKeySuggestionMixin",
    "MariaDBIndexSuggestionMixin",
    "MariaDBPartitionAddSuggestionMixin",
    "MariaDBPartitionAnalyzeSuggestionMixin",
    "MariaDBPartitionAttachSuggestionMixin",
    "MariaDBPartitionBuildSuggestionMixin",
    "MariaDBPartitionCheckSuggestionMixin",
    "MariaDBPartitionCoalesceSuggestionMixin",
    "MariaDBPartitionDetachSuggestionMixin",
    "MariaDBPartitionDropSuggestionMixin",
    "MariaDBPartitionExchangeSuggestionMixin",
    "MariaDBPartitionMoveSuggestionMixin",
    "MariaDBPartitionOptimizeSuggestionMixin",
    "MariaDBPartitionRebuildSuggestionMixin",
    "MariaDBPartitionRemovePartitioningSuggestionMixin",
    "MariaDBPartitionRepairSuggestionMixin",
    "MariaDBPartitionRetentionSuggestionMixin",
    "MariaDBPartitionSchemeChangeSuggestionMixin",
    "MariaDBPartitionSplitSuggestionMixin",
    "MariaDBPartitionSubMergeSuggestionMixin",
    "MariaDBPartitionSubSplitSuggestionMixin",
    "MariaDBPartitionTableDropSuggestionMixin",
    "MariaDBPartitionTruncateSuggestionMixin",
    "MariaDBSpecificColumnTypeSuggestionMixin",
    "MariaDBSpecificDataAdapterSuggestionMixin",
    "MariaDBSpecificDataTypeSuggestionMixin",
    "MariaDBStorageEngineSuggestionMixin",
    "MariaDBStringConcatenationSuggestionMixin",
    "MariaDBSubstituteTypeSuggestionMixin",
    "MariaDBTableConstraintChangeSuggestionMixin",
    "MariaDBTableIndexChangeSuggestionMixin",
    "MariaDBTableReshapeSuggestionMixin",
    "MariaDBTextEncodingSuggestionMixin",
]
