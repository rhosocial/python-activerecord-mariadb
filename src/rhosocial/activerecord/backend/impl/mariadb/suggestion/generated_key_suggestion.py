# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/generated_key_suggestion.py
"""MariaDB's generated-key answer.

MariaDB has two mechanisms that can supply a generated key: the parameterless
``AUTO_INCREMENT`` marker (every supported version) and a ``SEQUENCE`` object
(10.3+). ``GENERATED ... AS IDENTITY`` and ``SERIAL`` are separate mechanisms
the server does not accept; a request for either is refused by name with the
mechanisms that are actually available, never replaced silently.

The answer is assembled from the dialect's own probes so a version window or a
future capability change moves the answer with it. It renders nothing itself:
the returned clauses own their SQL spelling through the dialect's formatters.
A capability that is false produces a refusal value, never an exception.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Dict, Tuple

from rhosocial.activerecord.backend.suggestion.definitions import (
    GeneratedKeyAction,
    GeneratedKeyOrigin,
    GeneratedKeyPreference,
    GeneratedKeyProperty,
    GeneratedKeyRequest,
    GeneratedKeySequencePlan,
    GeneratedKeySuggestion,
    GeneratedMechanism,
    accepted_option_values,
    option_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    SuggestionPropertyReport,
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
)

from ....expression.statements import AutoIncrementClause, IdentityClause

__all__ = ["MariaDBGeneratedKeySuggestionMixin"]

#: One immutable default is impossible here: ``default_type`` is required, so
#: the protocol (and this method) has no default request.


class MariaDBGeneratedKeySuggestionMixin:
    """MariaDB's answer for a requested generated-key declaration."""

    def _identity_option_probes(self) -> Dict[str, bool]:
        """The option probes the identity grammar's clause keywords consume."""
        return {
            "generation": self.supports_identity_generation_always(),
            "start": self.supports_identity_start(),
            "increment": self.supports_identity_increment(),
            "minvalue": self.supports_identity_minvalue(),
            "maxvalue": self.supports_identity_maxvalue(),
            "cycle": self.supports_identity_cycle(),
        }

    def _sequence_option_probes(self) -> Dict[str, bool]:
        """The option probes the sequence plan's creation recipe consumes."""
        return {
            "generation": False,
            "start": self.supports_sequence_start(),
            "increment": self.supports_sequence_increment(),
            "minvalue": self.supports_sequence_minvalue(),
            "maxvalue": self.supports_sequence_maxvalue(),
            "cycle": self.supports_sequence_cycle(),
        }

    def _available_mechanisms(self) -> Tuple[GeneratedMechanism, ...]:
        """The mechanisms this dialect can actually declare on this server."""
        available = []
        if self.supports_auto_increment_column():
            available.append(GeneratedMechanism.AUTO_INCREMENT)
        if self.supports_identity_column():
            available.append(GeneratedMechanism.IDENTITY)
        if self.supports_sequence() and self.supports_create_sequence():
            available.append(GeneratedMechanism.SEQUENCE)
        return tuple(available)

    def _refuse(
        self, request: GeneratedKeyRequest, preference: GeneratedKeyPreference, reason: str
    ) -> GeneratedKeySuggestion:
        """Answer a refusal with the mechanisms that are on offer.

        A refusal must name at least one alternative; when the dialect offers
        nothing else at all, the honest answer is a satisfied no-action value
        (the plan's "do not implement the protocol" case cannot be expressed by
        a mixin that is always composed). In practice ``AUTO_INCREMENT`` is
        always available on MariaDB, so the refusal branch is the one taken.
        """
        alternatives = tuple(
            mechanism
            for mechanism in self._available_mechanisms()
            if mechanism.value != preference.value
        )
        if not alternatives:
            return GeneratedKeySuggestion.no_action(
                reason=reason,
                options=option_reports(request.options, {}, preference.value),
            )
        return GeneratedKeySuggestion.refused(
            alternatives=alternatives,
            reason=reason,
            options=option_reports(request.options, {}, preference.value),
        )

    def _property_reports(
        self, request: GeneratedKeyRequest, answer: GeneratedKeySuggestion
    ) -> Tuple[SuggestionPropertyReport, ...]:
        """One report per requested property, derived from the answer."""
        honoured = []
        reasons = {}
        for item in request.requested:
            if item is GeneratedKeyProperty.PREFERENCE:
                if answer.status is not SuggestionAnswerStatus.REFUSED:
                    honoured.append(item.value)
                else:
                    reasons[item.value] = answer.reason
            elif item is GeneratedKeyProperty.OPTIONS:
                if all(report.honoured for report in answer.options):
                    honoured.append(item.value)
                else:
                    reasons[item.value] = "the mechanism cannot express every requested option"
            elif item is GeneratedKeyProperty.SEQUENCE:
                if answer.sequence is not None:
                    honoured.append(item.value)
                else:
                    reasons[item.value] = "this answer needs no sequence object"
            else:  # STORAGE_TYPE
                if answer.storage_type is not None:
                    honoured.append(item.value)
                else:
                    reasons[item.value] = "this mechanism embeds no storage type"
        return suggestion_property_reports(
            [item.value for item in request.requested], honoured, reasons
        )

    def suggest_generated_key(self, request: GeneratedKeyRequest) -> GeneratedKeySuggestion:
        """Answer with AUTO_INCREMENT, IDENTITY, a sequence plan, or a refusal."""
        preference = request.preference
        if preference in (
            GeneratedKeyPreference.ANY,
            GeneratedKeyPreference.AUTO_INCREMENT,
        ):
            if not self.supports_auto_increment_column():
                answer = self._refuse(
                    request,
                    preference,
                    f"{self.name} cannot declare an AUTO_INCREMENT column on this "
                    "server; use a sequence's next value instead.",
                )
            else:
                answer = GeneratedKeySuggestion.valued(
                    GeneratedMechanism.AUTO_INCREMENT,
                    GeneratedKeyOrigin.NATIVE,
                    GeneratedKeyAction.GENERATE,
                    storage_type=request.default_type,
                    clause=AutoIncrementClause(self),
                    options=option_reports(request.options, {}, "AUTO_INCREMENT"),
                )
        elif preference is GeneratedKeyPreference.IDENTITY:
            if not self.supports_identity_column():
                answer = self._refuse(
                    request,
                    preference,
                    f"{self.name} does not accept GENERATED ... AS IDENTITY; "
                    "declare AUTO_INCREMENT or use a sequence's next value.",
                )
            else:
                accepted = self._identity_option_probes()
                answer = GeneratedKeySuggestion.valued(
                    GeneratedMechanism.IDENTITY,
                    GeneratedKeyOrigin.NATIVE,
                    GeneratedKeyAction.GENERATE,
                    storage_type=request.default_type,
                    clause=IdentityClause(
                        self, **accepted_option_values(request.options, accepted)
                    ),
                    options=option_reports(request.options, accepted, "IDENTITY"),
                )
        elif preference is GeneratedKeyPreference.SEQUENCE:
            if not (self.supports_sequence() and self.supports_create_sequence()):
                answer = self._refuse(
                    request,
                    preference,
                    f"{self.name} has no SEQUENCE object here; " "declare AUTO_INCREMENT instead.",
                )
            else:
                accepted = self._sequence_option_probes()
                sequence_options = option_reports(request.options, accepted, "SEQUENCE")
                answer = GeneratedKeySuggestion.valued(
                    GeneratedMechanism.SEQUENCE,
                    GeneratedKeyOrigin.NATIVE,
                    GeneratedKeyAction.NO_ACTION,
                    options=sequence_options,
                    sequence=GeneratedKeySequencePlan(
                        create=True,
                        name=None,
                        schema=request.namespace,
                        owned_by=request.owner,
                        options=sequence_options,
                    ),
                )
        else:  # SERIAL
            answer = self._refuse(
                request,
                preference,
                f"{self.name} has no SERIAL type; SERIAL is a PostgreSQL spelling. "
                "Declare AUTO_INCREMENT or use a sequence's next value.",
            )
        return replace(answer, property_reports=self._property_reports(request, answer))
