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
the driver's packet handling at send time. The same batch can succeed on one
session and be refused with errno 1153 on another after an operator changes the
setting.
"""

from ....suggestion import BatchLimitsSuggestion


class MariaDBBatchLimitsSuggestionMixin:
    """Report that MariaDB declares no static batch ceiling."""

    def suggest_batch_limits(self) -> BatchLimitsSuggestion:
        """Answer with no limits on any dimension.

        All three fields stay ``None``: the ceiling is ``max_allowed_packet``,
        a runtime byte budget over a statement whose text and bound values are
        only known when it is sent. No row or parameter count follows from it,
        and this backend does not invent one. ``rows_per_batch()`` therefore
        also answers ``None``.
        """
        return BatchLimitsSuggestion()


__all__ = ["MariaDBBatchLimitsSuggestionMixin"]
