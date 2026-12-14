# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/function_suggestion.py
"""MariaDB's SQL function catalogue suggestion."""

from __future__ import annotations

from rhosocial.activerecord.backend.suggestion.definitions.functions import (
    FunctionEntry,
    FunctionRequest,
    FunctionSuggestion,
    function_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    type_property_reports,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_FUNCTION_REQUEST = FunctionRequest()


class MariaDBFunctionSuggestionMixin:
    """The catalogue half of MariaDB's function answer."""

    def suggest_functions(
        self, request: FunctionRequest = _DEFAULT_FUNCTION_REQUEST
    ) -> FunctionSuggestion:
        """Return the SQL function catalogue this dialect renders.

        The answer is a catalogue, not a support switch, so it is a
        suggestion value rather than a ``supports_*`` flag. Only the names
        this dialect can render on this version appear in the set. This method
        combines:
        1. Core functions from rhosocial.activerecord.backend.expression.functions
        2. MariaDB-specific functions from rhosocial.activerecord.backend.impl.mariadb.functions

        Every name the caller asked about gets an entry: a supported name is
        valued, an unsupported one is absent with the version window (or the
        lack of a spelling) as its reason.
        """
        # The version table stays on the mixin that owns it; this method
        # reaches it through the instance at call time, so no import cycle is
        # introduced.
        from rhosocial.activerecord.backend.expression.functions import __all__ as core_functions

        from rhosocial.activerecord.backend.impl.mariadb import functions as mariadb_functions

        expression_constructors = {
            "xmlagg",
            "xmlattributes",
            "xmlcomment",
            "xmlconcat",
            "xmlelement",
            "xmlexists",
            "xmlforest",
            "xmlparse",
            "xmlpi",
            "xmlquery",
            "xmlroot",
            "xmlserialize",
            "xmltable",
        }
        supported = set()
        for func_name in core_functions:
            if func_name not in expression_constructors:
                supported.add(func_name)

        for func_name in mariadb_functions.__all__:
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

        entries = {}
        for name in request.functions:
            if name in supported:
                entries[name] = FunctionEntry(
                    SuggestionAnswerStatus.SATISFIED,
                    SuggestionValueState.VALUED,
                )
                continue
            window = self._MARIADB_FUNCTION_VERSIONS.get(name)
            if window is None:
                reason = "not rendered by this dialect"
            else:
                minimum, maximum = window
                reason = (
                    f"outside MariaDB's version window for {name}"
                    f" (min={minimum!r}, max={maximum!r})"
                )
            entries[name] = FunctionEntry(
                SuggestionAnswerStatus.SATISFIED,
                SuggestionValueState.ABSENT,
                reason=reason,
            )
        reports = type_property_reports(request.requested, request.requested)
        return function_answer(supported, entries, request, reports)


__all__ = ["MariaDBFunctionSuggestionMixin"]
