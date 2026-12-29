# src/rhosocial/activerecord/backend/impl/mariadb/mixins/upsert.py
"""MariaDB upsert support mixin."""

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError


class MariaDBUpsertMixin:
    """MariaDB UPSERT (ON DUPLICATE KEY UPDATE) support."""
    # One master switch gates the whole group; the validator reads it.
    __capability_gate__ = True

    def supports_upsert(self) -> bool:
        """UPSERT (ON DUPLICATE KEY UPDATE) is supported."""
        return True

    def supports_on_conflict_clause(self) -> bool:
        """MariaDB expresses upsert via ON DUPLICATE KEY UPDATE."""
        return True

    def supports_on_conflict_target(self) -> bool:
        """False: ON DUPLICATE KEY fires on any unique violation."""
        return False

    def supports_on_conflict_do_nothing(self) -> bool:
        """False: MariaDB has no DO NOTHING form (INSERT IGNORE is not it)."""
        return False

    def supports_on_conflict_do_update(self) -> bool:
        return True

    def supports_on_conflict_update_where(self) -> bool:
        """False: ON DUPLICATE KEY UPDATE has no WHERE clause."""
        return False

    def validate_upsert_gate(self, expr) -> bool:
        """One check: UPSERT is supported. Returns True or raises.

        The expression parameter mirrors the shared protocol's validator, so
        the override is signature-compatible with the interface it replaces.
        """
        if not self.supports_upsert():
            raise UnsupportedFeatureError(self.name, "UPSERT")
        return True


__all__ = ['MariaDBUpsertMixin']
