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
"""

from typing import Dict, Tuple

from rhosocial.activerecord.backend.suggestion.definitions import (
    GeneratedKeyAction,
    GeneratedKeyOrigin,
    GeneratedKeyPreference,
    GeneratedKeyRequest,
    GeneratedKeySequencePlan,
    GeneratedKeySuggestion,
    GeneratedMechanism,
    accepted_option_values,
    option_reports,
)

from ....expression.statements import AutoIncrementClause, IdentityClause

__all__ = ["MariaDBGeneratedKeySuggestionMixin"]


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
        """Answer ``UNSUPPORTED`` with the mechanisms that are on offer."""
        return GeneratedKeySuggestion(
            mechanism=GeneratedMechanism.NONE,
            origin=GeneratedKeyOrigin.ABSENT,
            action=GeneratedKeyAction.UNSUPPORTED,
            options=option_reports(request.options, {}, preference.value),
            alternatives=self._available_mechanisms(),
            reason=reason,
        )

    def suggest_generated_key(self, request: GeneratedKeyRequest) -> GeneratedKeySuggestion:
        """Answer with AUTO_INCREMENT, IDENTITY, a sequence plan, or a refusal."""
        preference = request.preference
        if preference in (
            GeneratedKeyPreference.ANY,
            GeneratedKeyPreference.AUTO_INCREMENT,
        ):
            if not self.supports_auto_increment_column():
                from ....dialect.exceptions import UnsupportedFeatureError

                raise UnsupportedFeatureError(
                    self.name,
                    "AUTO_INCREMENT column",
                    "This dialect has withdrawn support for the AUTO_INCREMENT marker.",
                )
            return GeneratedKeySuggestion(
                mechanism=GeneratedMechanism.AUTO_INCREMENT,
                origin=GeneratedKeyOrigin.NATIVE,
                action=GeneratedKeyAction.GENERATE,
                storage_type=request.default_type,
                clause=AutoIncrementClause(self),
                options=option_reports(request.options, {}, "AUTO_INCREMENT"),
            )

        if preference is GeneratedKeyPreference.IDENTITY:
            if not self.supports_identity_column():
                return self._refuse(
                    request,
                    preference,
                    f"{self.name} does not accept GENERATED ... AS IDENTITY; "
                    "declare AUTO_INCREMENT or use a sequence's next value.",
                )
            accepted = self._identity_option_probes()
            return GeneratedKeySuggestion(
                mechanism=GeneratedMechanism.IDENTITY,
                origin=GeneratedKeyOrigin.NATIVE,
                action=GeneratedKeyAction.GENERATE,
                storage_type=request.default_type,
                clause=IdentityClause(self, **accepted_option_values(request.options, accepted)),
                options=option_reports(request.options, accepted, "IDENTITY"),
            )

        if preference is GeneratedKeyPreference.SEQUENCE:
            if not (self.supports_sequence() and self.supports_create_sequence()):
                return self._refuse(
                    request,
                    preference,
                    f"{self.name} has no SEQUENCE object here; "
                    "declare AUTO_INCREMENT instead.",
                )
            accepted = self._sequence_option_probes()
            return GeneratedKeySuggestion(
                mechanism=GeneratedMechanism.SEQUENCE,
                origin=GeneratedKeyOrigin.NATIVE,
                action=GeneratedKeyAction.NO_ACTION,
                sequence=GeneratedKeySequencePlan(
                    create=True,
                    name=None,
                    owned_by=request.owner,
                    options=option_reports(request.options, accepted, "SEQUENCE"),
                ),
            )

        return self._refuse(
            request,
            preference,
            f"{self.name} has no SERIAL type; SERIAL is a PostgreSQL spelling. "
            "Declare AUTO_INCREMENT or use a sequence's next value.",
        )
