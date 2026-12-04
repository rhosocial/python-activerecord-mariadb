# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_merge_suggestion.py
"""MariaDB's partition merge suggestion.

MariaDB has no ``MERGE PARTITION`` DDL, so the answer is unconditional
``False``. Core's ``MergeSupport`` is the unrelated SQL MERGE DML statement;
the only MariaDB operation that folds partitions is COALESCE (HASH/KEY), which
is already the table-alter suggestion, not a merge of adjacent RANGE/LIST
partitions.
"""

from ....suggestion import (
    PartitionMergeSuggestion,
    PartitionRequest,
    partition_property_reports,
)
from ._common import _MariaDBPartitionSuggestionBase


class MariaDBPartitionMergeSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Answer MariaDB's lack of ``MERGE PARTITION`` DDL explicitly."""

    def suggest_partition_merge(self, request: PartitionRequest) -> PartitionMergeSuggestion:
        """MariaDB has no ``MERGE PARTITION`` DDL; answer explicit unsupported.

        Core's ``MergeSupport`` is the unrelated SQL MERGE DML statement. The
        only MariaDB operation that folds partitions is COALESCE (HASH/KEY),
        which is already the table-alter suggestion -- it is not a merge of two
        adjacent RANGE/LIST partitions, so merge is unconditionally false.
        """
        return PartitionMergeSuggestion(
            False,
            reason="MariaDB has no MERGE PARTITION DDL",
            property_reports=partition_property_reports(
                request.requested,
                (),
                {name: "MERGE PARTITION is unavailable" for name in request.requested},
            ),
        )
