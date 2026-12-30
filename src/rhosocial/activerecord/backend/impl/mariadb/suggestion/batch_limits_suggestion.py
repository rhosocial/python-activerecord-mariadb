# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/batch_limits_suggestion.py
"""MariaDB's static batch dimensions: none.

MariaDB publishes no static limit on the number of bound parameters one
statement may carry. The prepared-statement protocol accepts as many
placeholders as the statement text holds; ``max_prepared_stmt_count`` bounds
how many prepared statements exist on the server, not how many parameters one
statement binds, and it is a global runtime setting besides.

What the server does bound is the packet: ``max_allowed_packet`` is "the
maximum size in bytes of a packet or a generated/intermediate string"
(https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#max_allowed_packet).
It is a runtime setting -- global scope, dynamic globally, defaulting to 16 MiB
and ranging from 1 KiB to 1 GiB -- and the client side has a setting and a
default of its own (1 GiB). A row count cannot be derived from it here: the
packet contains the statement text plus every encoded bound value, so the
number of rows that fit depends on the column widths, the adapter encodings and
the driver's packet handling at send time.
"""

from __future__ import annotations

from rhosocial.activerecord.backend.suggestion.definitions.batch_limits import (
    BatchLimitProperty,
    BatchLimitsRequest,
    BatchLimitsSuggestion,
    BatchLimitStrategy,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_BATCH_LIMITS_REQUEST = BatchLimitsRequest()


class MariaDBBatchLimitsSuggestionMixin:
    """Report that MariaDB declares no static batch ceiling."""

    def suggest_batch_limits(
        self, request: BatchLimitsRequest = _DEFAULT_BATCH_LIMITS_REQUEST
    ) -> BatchLimitsSuggestion:
        """Answer with no static dimension, refusing an explicit packet ask.

        All dimension fields stay ``None``: the ceiling is ``max_allowed_packet``,
        a runtime byte budget over a statement whose text and bound values are
        only known when it is sent. No row or parameter count follows from it,
        and this backend does not invent one.

        A caller that explicitly asks for the packet dimension (by supplying a
        formatted length or requesting ``MAX_SQL_LENGTH``) gets a refusal that
        names the two real strategies -- smaller batches, or raising the
        server/client packet setting -- instead of a silent ``None``.
        """
        reasons = {
            BatchLimitProperty.MAX_ROWS.value: (
                "MariaDB declares no static row limit for one statement"
            ),
            BatchLimitProperty.MAX_PARAMETERS.value: (
                "the parameter budget is max_allowed_packet, a runtime setting"
            ),
            BatchLimitProperty.MAX_SQL_LENGTH.value: (
                "the statement size is max_allowed_packet, a runtime setting"
            ),
            BatchLimitProperty.DEFAULT_ROWS.value: ("MariaDB suggests no default batch size"),
            BatchLimitProperty.ROWS_PER_STATEMENT.value: ("no static dimension bounds a row count"),
        }
        requested = [property_.value for property_ in request.requested]
        if request.sql_length is not None or BatchLimitProperty.MAX_SQL_LENGTH in request.requested:
            return BatchLimitsSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(
                    BatchLimitStrategy.SMALLER_BATCH,
                    BatchLimitStrategy.RAISE_PACKET_SETTING,
                ),
                reason=(
                    "max_allowed_packet is a runtime setting (server and client), "
                    "so no static SQL length can be declared; split the batch or "
                    "raise the packet setting instead"
                ),
                property_reports=suggestion_property_reports(requested, [], reasons),
            )
        return BatchLimitsSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.ABSENT,
            reason="MariaDB declares no static batch ceiling",
            property_reports=suggestion_property_reports(requested, [], reasons),
        )


__all__ = ["MariaDBBatchLimitsSuggestionMixin"]
