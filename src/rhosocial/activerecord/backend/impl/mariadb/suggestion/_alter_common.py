# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/_alter_common.py
"""Shared answer creators for MariaDB's per-operation ALTER suggestions.

One ALTER operation is one protocol, one method and one value class.  The
mixins share only the construction of the answer -- property reports, failure
policy and advisories -- and never dispatch between operations: every
``suggest_alter_<operation>`` decides its own statement chain.

MariaDB commits each DDL statement implicitly, so a multi-step chain is
``STOP_AND_REPORT`` with the usual advisories, never ``ATOMIC``.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence, Type

from ....expression.objects import Table
from ....suggestion import (
    AlterTableProperty,
    ChangePointFallback,
    SuggestionAnswerStatus,
    SuggestionValueState,
    chain_advisories,
    failure_policy,
    suggestion_property_reports,
)

#: The reason recorded for a requested property a refusal did not honour.
_REFUSED_REASON = "the operation was refused"


class _MariaDBAlterSuggestionBase:
    """Answer creators shared by MariaDB's per-operation ALTER mixins."""

    def _table(self, request: Any) -> Optional[Table]:
        """The request's table when it is a real expression reference."""
        table = request.table
        return table if isinstance(table, Table) else None

    def _no_table(self, value_class: Type[Any], request: Any) -> Any:
        """Refuse an operation that has no table to address."""
        return self._refused(
            value_class,
            request,
            fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            reason="ALTER TABLE needs an expression Table reference",
            reasons={AlterTableProperty.TABLE: "no expression Table reference was supplied"},
        )

    def _valued(
        self,
        value_class: Type[Any],
        request: Any,
        steps: Sequence[Any],
        *,
        honoured: Sequence[Any] = (),
        reasons: Optional[Mapping[Any, str]] = None,
        requires_data: bool = False,
    ) -> Any:
        """Create a satisfied answer carrying an executable step chain."""
        steps = tuple(steps)
        transactional = bool(self.supports_transactional_ddl())
        return value_class(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            steps=steps,
            property_reports=suggestion_property_reports(request.requested, honoured, reasons),
            failure_policy=failure_policy(transactional, len(steps)),
            advisories=chain_advisories(transactional, len(steps)),
            requires_data=bool(requires_data),
        )

    def _absent(
        self,
        value_class: Type[Any],
        request: Any,
        *,
        honoured: Sequence[Any] = (),
        reasons: Optional[Mapping[Any, str]] = None,
    ) -> Any:
        """Create a satisfied no-action answer for the requested operation."""
        return value_class(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.ABSENT,
            property_reports=suggestion_property_reports(request.requested, honoured, reasons),
        )

    def _refused(
        self,
        value_class: Type[Any],
        request: Any,
        *,
        reason: str,
        alternatives: Sequence[Any] = (),
        fallbacks: Sequence[Any] = (ChangePointFallback.MIGRATION,),
        honoured: Sequence[Any] = (),
        reasons: Optional[Mapping[Any, str]] = None,
    ) -> Any:
        """Create an operation-specific refusal with a typed route and a reason."""
        merged = {item: _REFUSED_REASON for item in request.requested}
        merged.update(reasons or {})
        return value_class(
            status=SuggestionAnswerStatus.REFUSED,
            state=SuggestionValueState.ABSENT,
            alternatives=tuple(alternatives),
            fallbacks=tuple(fallbacks),
            reason=reason,
            property_reports=suggestion_property_reports(request.requested, honoured, merged),
        )
