# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/string_concatenation_suggestion.py
"""MariaDB's string-concatenation suggestion: ``CONCAT(a, b)``.

``||`` is logical OR unless the server runs with ``PIPES_AS_CONCAT``, so the
function is the only unconditional spelling. The mechanism vocabulary is
closed (operator or function); the function name stays engine-open and is
checked against the dialect's catalogue by the shared contract.
"""

from __future__ import annotations

from rhosocial.activerecord.backend.suggestion.definitions.string_concatenation import (
    StringConcatenationRequest,
    StringConcatenationSuggestion,
    concatenation_answer,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_STRING_CONCATENATION_REQUEST = StringConcatenationRequest()


class MariaDBStringConcatenationSuggestionMixin:
    """Answer core's ``StringConcatenationSuggestionSupport`` protocol.

    Deliberately a plain class, not a subclass of the runtime-checkable Protocol:
    that would insert a Protocol into the dialect MRO ahead of ``SQLDialectBase``
    and swallow ``super().__init__()`` (which sets ``strict_validation``).
    """

    def suggest_string_concatenation(
        self,
        request: StringConcatenationRequest = _DEFAULT_STRING_CONCATENATION_REQUEST,
    ) -> StringConcatenationSuggestion:
        """Answer with the function spelling, refusing ``||`` when asked strictly.

        ``||`` is only concatenation under the ``PIPES_AS_CONCAT`` SQL mode,
        which is session state rather than a capability, so the unconditional
        answer is the function. A caller that insists on the operator is
        refused with the function as the alternative; a lenient one is
        downgraded with an ``honoured=False`` report.
        """
        from ..mixins.function import MariaDBFunctionMixin

        declared = self.STRING_CONCATENATION if isinstance(self, MariaDBFunctionMixin) else None
        return concatenation_answer(
            declared if isinstance(declared, str) else None,
            request,
            "MariaDB",
        )


__all__ = ["MariaDBStringConcatenationSuggestionMixin"]
