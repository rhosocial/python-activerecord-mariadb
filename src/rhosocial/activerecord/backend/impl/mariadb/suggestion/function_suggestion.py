# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/function_suggestion.py
"""MariaDB's SQL function catalogue suggestion."""

from rhosocial.activerecord.backend.suggestion.definitions import FunctionSuggestion


class MariaDBFunctionSuggestionMixin:
    """The catalogue half of MariaDB's function answer."""

    def suggest_functions(self) -> FunctionSuggestion:
        """Return the SQL function catalogue this dialect renders.

        The answer is a catalogue, not a support switch, so it is a
        suggestion value rather than a ``supports_*`` flag. This method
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
        result = {}
        for func_name in core_functions:
            if func_name not in expression_constructors:
                result[func_name] = True

        mariadb_funcs = getattr(mariadb_functions, "__all__", [])
        for func_name in mariadb_funcs:
            if func_name in self._MARIADB_FUNCTION_VERSIONS:
                result[func_name] = self._is_mariadb_function_supported(func_name)
            elif func_name not in result:
                result[func_name] = True

        return FunctionSuggestion(result)


__all__ = ["MariaDBFunctionSuggestionMixin"]
