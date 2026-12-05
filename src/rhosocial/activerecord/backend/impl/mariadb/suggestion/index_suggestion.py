# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/index_suggestion.py
"""MariaDB's index-type suggestion."""

from rhosocial.activerecord.backend.suggestion.definitions import IndexTypeSuggestion


class MariaDBIndexSuggestionMixin:
    """Answer core's ``IndexTypeSuggestionSupport`` protocol.

    MariaDB's ``CREATE INDEX`` grammar carries an ``index_type`` clause spelled
    ``USING {BTREE | HASH}`` (RTREE is the spatial-only third member, and is
    reached through ``SPATIAL`` indexes rather than offered here). ``FULLTEXT``
    and ``SPATIAL`` are index *kinds* -- ``CREATE FULLTEXT INDEX`` /
    ``CREATE SPATIAL INDEX`` -- not values of the ``USING`` clause, so they are
    not listed as types.

    ``HASH`` is engine-dependent: the MEMORY and NDB engines implement hash
    indexes, while InnoDB -- the engine this dialect recommends for ordinary
    tables -- accepts ``USING HASH`` in its grammar but builds a B-tree under
    it, so the member describes the accepted spelling rather than a promise of
    a hash access path on every engine.

    Deliberately a plain class, not a subclass of the runtime-checkable
    protocol: that would put a Protocol into the dialect MRO ahead of
    ``SQLDialectBase`` and swallow ``super().__init__()``.
    """

    def suggest_index_types(self) -> IndexTypeSuggestion:
        """Return the index types MariaDB accepts in ``USING``."""
        return IndexTypeSuggestion(types=("BTREE", "HASH"))


__all__ = ["MariaDBIndexSuggestionMixin"]
