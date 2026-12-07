# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/__init__.py
"""MariaDB's concrete backend-suggestion implementations.

Suggestion data classes live in ``backend.suggestion`` (core); this package holds
only MariaDB's answers to the suggestion protocols, kept separate from
``backend.impl.mariadb.mixins`` so no core mixin can shadow them in the dialect
MRO. One suggestion per file, mirroring SQLite's suggestion package; the partition-lifecycle points form one maintenance family in ``partition_maintenance_suggestion.py``, so one method answers every operation instead of eight mixins.
"""

from .batch_limits_suggestion import MariaDBBatchLimitsSuggestionMixin
from .column_reorder_suggestion import MariaDBColumnReorderSuggestionMixin
from .column_type_suggestion import MariaDBColumnTypeSuggestionMixin
from .create_table_layout_suggestion import MariaDBCreateTableLayoutSuggestionMixin
from .data_adapter_suggestion import MariaDBDataAdapterSuggestionMixin
from .data_type_suggestion import MariaDBDataTypeSuggestionMixin
from .data_type_suggestions import MARIADB_DATA_TYPE_SUGGESTIONS, MariaDBDataTypeSuggestionsMixin
from .dml_returning_suggestion import MariaDBDMLReturningSuggestionMixin
from .explain_format_suggestion import MariaDBExplainFormatSuggestionMixin
from .specific_column_type_suggestion import MariaDBSpecificColumnTypeSuggestionMixin
from .specific_data_adapter_suggestion import MariaDBSpecificDataAdapterSuggestionMixin
from .specific_data_type_suggestion import MariaDBSpecificDataTypeSuggestionMixin
from .function_suggestion import MariaDBFunctionSuggestionMixin
from .generated_key_suggestion import MariaDBGeneratedKeySuggestionMixin
from .index_suggestion import MariaDBIndexSuggestionMixin
from .partition_maintenance_suggestion import (
    MariaDBPartitionMaintenanceSuggestionMixin,
)
from .partition_scheme_change_suggestion import MariaDBPartitionSchemeChangeSuggestionMixin
from .string_concatenation_suggestion import MariaDBStringConcatenationSuggestionMixin
from .storage_engine_suggestion import MariaDBStorageEngineSuggestionMixin
from .substitute_type_suggestion import MariaDBSubstituteTypeSuggestionMixin
from .text_encoding_suggestion import MariaDBTextEncodingSuggestionMixin
from .table_constraint_change_suggestion import MariaDBTableConstraintChangeSuggestionMixin
from .table_index_change_suggestion import MariaDBTableIndexChangeSuggestionMixin

__all__ = [
    "MARIADB_DATA_TYPE_SUGGESTIONS",
    "MariaDBBatchLimitsSuggestionMixin",
    "MariaDBColumnReorderSuggestionMixin",
    "MariaDBColumnTypeSuggestionMixin",
    "MariaDBCreateTableLayoutSuggestionMixin",
    "MariaDBDataAdapterSuggestionMixin",
    "MariaDBDataTypeSuggestionMixin",
    "MariaDBDataTypeSuggestionsMixin",
    "MariaDBDMLReturningSuggestionMixin",
    "MariaDBExplainFormatSuggestionMixin",
    "MariaDBSpecificColumnTypeSuggestionMixin",
    "MariaDBSpecificDataAdapterSuggestionMixin",
    "MariaDBSpecificDataTypeSuggestionMixin",
    "MariaDBFunctionSuggestionMixin",
    "MariaDBGeneratedKeySuggestionMixin",
    "MariaDBIndexSuggestionMixin",
    "MariaDBPartitionMaintenanceSuggestionMixin",
    "MariaDBPartitionSchemeChangeSuggestionMixin",
    "MariaDBStringConcatenationSuggestionMixin",
    "MariaDBStorageEngineSuggestionMixin",
    "MariaDBSubstituteTypeSuggestionMixin",
    "MariaDBTextEncodingSuggestionMixin",
    "MariaDBTableConstraintChangeSuggestionMixin",
    "MariaDBTableIndexChangeSuggestionMixin",
]
