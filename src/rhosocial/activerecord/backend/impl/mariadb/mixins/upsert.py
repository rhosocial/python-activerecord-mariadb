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

    def validate_upsert_gate(self, expr) -> bool:
        """One check: UPSERT is supported. Returns True or raises.

        The expression parameter mirrors the shared protocol's validator, so
        the override is signature-compatible with the interface it replaces.
        """
        if not self.supports_upsert():
            raise UnsupportedFeatureError(self.name, "UPSERT")
        return True

    def get_upsert_syntax_type(self) -> str:
        """MariaDB uses ON DUPLICATE KEY UPDATE syntax."""
        return "ON DUPLICATE KEY"


__all__ = ['MariaDBUpsertMixin']
