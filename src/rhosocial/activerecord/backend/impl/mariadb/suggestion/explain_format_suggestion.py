# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/explain_format_suggestion.py
"""MariaDB's preferred EXPLAIN format."""

from rhosocial.activerecord.backend.suggestion.definitions import ExplainFormatSuggestion


class MariaDBExplainFormatSuggestionMixin:
    """Answer core's ``ExplainFormatSuggestionSupport`` protocol.

    MariaDB's grammar has an ``EXPLAIN FORMAT=JSON`` spelling from **10.6**
    onwards -- the release line documented for the ``FORMAT=JSON`` output
    (https://mariadb.com/docs/server/reference/sql-statements/administrative-sql-statements/analyze-and-explain-statements/explain-format-json).
    That is the same ``EXPLAIN_FORMAT`` boundary ``supports_explain_format_json``
    reads, so the recommendation and the per-format switch cannot disagree.

    Releases 10.2--10.5 have no ``FORMAT`` clause at all. The suggestion still
    names JSON: core's ``ExplainOptions.resolve`` consults
    ``supports_explain_format_json`` before accepting it, and leaves the
    historical plain ``EXPLAIN`` in place where the switch answers False.

    Deliberately a plain class, not a subclass of the runtime-checkable
    protocol: that would put a Protocol into the dialect MRO ahead of
    ``SQLDialectBase`` and swallow ``super().__init__()``.
    """

    def suggest_explain_format(self) -> ExplainFormatSuggestion:
        """Return the EXPLAIN output format MariaDB recommends."""
        return ExplainFormatSuggestion(
            format="JSON",
            reason=(
                "FORMAT=JSON is MariaDB's machine-readable plan, supported "
                "from 10.6; below that the grammar has no FORMAT clause."
            ),
        )


__all__ = ["MariaDBExplainFormatSuggestionMixin"]
