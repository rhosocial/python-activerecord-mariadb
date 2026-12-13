# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/function_suggestion.py
"""MariaDB's SQL function catalogue suggestion."""

from rhosocial.activerecord.backend.suggestion.definitions import FunctionSuggestion


class MariaDBFunctionSuggestionMixin:
    """The catalogue half of MariaDB's function answer."""

    def suggest_functions(self) -> FunctionSuggestion:
        """Return the SQL function catalogue this dialect renders.

        The answer is a catalogue, not a support switch, so it is a
        suggestion value rather than a ``supports_*`` flag. Only the names
        this dialect can render on this version appear in the set. This method
        combines:
        1. Core functions from rhosocial.activerecord.backend.expression.functions
        2. MariaDB-specific functions from rhosocial.activerecord.backend.impl.mariadb.functions
        """
        # The version table stays on the mixin that owns it; this method
        # reaches it through the instance at call time, so no import cycle is
        # introduced.
        from rhosocial.activerecord.backend.expression.functions import (
            __all__ as core_functions,
        )
        from rhosocial.activerecord.backend.impl.mariadb import functions as mariadb_functions

        expression_constructors = {
            "xmlagg", "xmlattributes", "xmlcomment", "xmlconcat",
            "xmlelement", "xmlexists", "xmlforest", "xmlparse",
            "xmlpi", "xmlquery", "xmlroot", "xmlserialize", "xmltable",
        }
        supported = set()
        for func_name in core_functions:
            if func_name not in expression_constructors:
                supported.add(func_name)

        mariadb_funcs = getattr(mariadb_functions, "__all__", [])
        for func_name in mariadb_funcs:
            if func_name in self._MARIADB_FUNCTION_VERSIONS:
                # A version-gated name is the version's answer even when core's
                # catalogue carries the same spelling: discard it below the
                # window rather than leaving the core entry in place.
                if self._is_mariadb_function_supported(func_name):
                    supported.add(func_name)
                else:
                    supported.discard(func_name)
            else:
                supported.add(func_name)

        return FunctionSuggestion(frozenset(supported), state="actions")


__all__ = ["MariaDBFunctionSuggestionMixin"]
