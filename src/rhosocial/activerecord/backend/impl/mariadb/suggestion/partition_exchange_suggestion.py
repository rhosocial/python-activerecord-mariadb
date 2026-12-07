# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/partition_exchange_suggestion.py
"""MariaDB's ``EXCHANGE PARTITION`` suggestion."""

from __future__ import annotations

from ....expression.objects import Table
from ....suggestion import PartitionExchangeSuggestion, PartitionOperation, PartitionProperty
from ..expression.operators.partition import MariaDBExchangePartitionStatement
from ._common import (
    _MariaDBPartitionSuggestionBase,
    _capability,
    _refused,
    _table,
    _valued,
)

__all__ = ["MariaDBPartitionExchangeSuggestionMixin"]


def _exchange_table(dialect, request):
    """Resolve exactly one standalone target table."""
    if len(request.target) != 1:
        return None
    target = request.target[0]
    if isinstance(target, Table):
        return target
    if isinstance(target, str) and target.strip():
        return Table(dialect, target)
    return None


class MariaDBPartitionExchangeSuggestionMixin(_MariaDBPartitionSuggestionBase):
    """Implement ``PartitionExchangeSuggestionSupport`` for MariaDB."""

    def suggest_partition_exchange(self, request) -> PartitionExchangeSuggestion:
        """Exchange one named partition with one standalone table."""
        table = _table(self, request)
        exchange_table = _exchange_table(self, request)
        names = tuple(
            name for name in request.names if isinstance(name, str) and name.strip()
        )
        name = names[0] if len(names) == 1 else None
        supported = _capability(self, "supports_exchange_partition")
        validation = request.validation
        validation_supported = (
            validation is None
            or (validation and _capability(self, "supports_exchange_partition_with_validation"))
            or (
                not validation
                and _capability(self, "supports_exchange_partition_without_validation")
            )
        )
        honoured = (
            ([PartitionProperty.TABLE] if table is not None else [])
            + ([PartitionProperty.NAMES] if name is not None else [])
            + ([PartitionProperty.TARGET] if exchange_table is not None else [])
            + ([PartitionProperty.VALIDATION] if validation_supported else [])
        )
        reasons = {
            PartitionProperty.TABLE: "no target table was supplied",
            PartitionProperty.NAMES: "exchange needs exactly one partition name",
            PartitionProperty.TARGET: "exchange needs exactly one standalone table",
            PartitionProperty.VALIDATION: "the requested validation spelling is unavailable",
        }
        if not supported or not validation_supported:
            return _refused(
                PartitionExchangeSuggestion,
                request,
                alternatives=(PartitionOperation.EXCHANGE,),
                honoured=honoured,
                reasons=reasons,
            )
        if table is None or exchange_table is None or name is None:
            return _refused(
                PartitionExchangeSuggestion,
                request,
                alternatives=(PartitionOperation.BUILD,),
                honoured=honoured,
                reasons=reasons,
            )
        operation = MariaDBExchangePartitionStatement(
            self,
            table,
            name,
            exchange_table,
            with_validation=validation is True,
            without_validation=validation is False,
        )
        return _valued(
            PartitionExchangeSuggestion,
            request,
            (operation,),
            honoured=honoured,
            reasons=reasons,
        )
