# src/rhosocial/activerecord/backend/impl/mariadb/mixins/filter_clause.py
"""MariaDB FILTER clause support mixin."""
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

from .backend import MARIADB_VERSION_BOUNDARIES


class MariaDBFilterClauseMixin:
    """MariaDB FILTER clause support.

    FILTER clause for aggregate functions is supported since MariaDB 10.2.
    """
    # One master switch gates the whole group; the validator reads it.
    __capability_gate__ = True

    def supports_filter_clause(self) -> bool:
        """FILTER clause is supported since MariaDB 10.2."""
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['WINDOW_FUNCTIONS'])

    def validate_filter_clause_gate(self, expr) -> bool:
        """One check: the FILTER clause is supported. Returns True or raises.

        The expression parameter mirrors the shared protocol's validator, so
        the override is signature-compatible with the interface it replaces.
        """
        if not self.supports_filter_clause():
            raise UnsupportedFeatureError(self.name, "FILTER clause")
        return True


__all__ = ['MariaDBFilterClauseMixin']
