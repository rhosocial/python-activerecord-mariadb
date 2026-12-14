# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/text_encoding_suggestion.py
"""MariaDB's text-encoding suggestion."""

from __future__ import annotations

from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion.definitions.table_options import (
    TextEncodingProfile,
    TextEncodingProperty,
    TextEncodingRequest,
    TextEncodingSuggestion,
)

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_TEXT_ENCODING_REQUEST = TextEncodingRequest()


class MariaDBTextEncodingSuggestionMixin:
    """Answer core's ``TextEncodingSuggestionSupport`` protocol.

    ``utf8mb4`` is MariaDB's 4-byte Unicode character set and the one an
    ordinary table should carry: ``utf8mb3``/``utf8`` cannot store emoji or
    supplementary-plane text. ``utf8mb4_general_ci`` is the collation the
    server pairs with ``utf8mb4`` by default, so naming it keeps the DDL
    identical on every supported release instead of inheriting whatever the
    server's ``collation_server`` happens to be.

    The pair is passed through this dialect's own validation, so a future
    version gate that removes either name makes this answer fail loudly here
    rather than render an unsupported DDL elsewhere.

    Deliberately a plain class, not a subclass of the runtime-checkable
    protocol: that would put a Protocol into the dialect MRO ahead of
    ``SQLDialectBase`` and swallow ``super().__init__()``.
    """

    def suggest_text_encoding(
        self, request: TextEncodingRequest = _DEFAULT_TEXT_ENCODING_REQUEST
    ) -> TextEncodingSuggestion:
        """Return the charset/collation MariaDB recommends."""
        profile = TextEncodingProfile(
            charset=self.validate_charset_name("utf8mb4"),
            collation=self.validate_collation_by_name("utf8mb4_general_ci"),
            supplementary_planes=True,
        )
        if request.requires_supplementary_planes and not profile.supplementary_planes:
            # No charset this dialect recommends can carry the request, so
            # there is nothing to refuse *towards*: an absent answer with the
            # reason is honest, while a refusal would need an alternative that
            # does not exist.
            return TextEncodingSuggestion(
                status=SuggestionAnswerStatus.SATISFIED,
                state=SuggestionValueState.ABSENT,
                reason="this dialect has no charset that stores supplementary planes",
                property_reports=suggestion_property_reports(
                    [property_.value for property_ in request.requested], []
                ),
            )
        honoured = []
        for property_ in request.requested:
            if property_ is TextEncodingProperty.CHARSET:
                honoured.append(property_.value)
            elif property_ is TextEncodingProperty.COLLATION and profile.collation is not None:
                honoured.append(property_.value)
            elif (
                property_ is TextEncodingProperty.SUPPLEMENTARY_PLANES
                and profile.supplementary_planes
            ):
                honoured.append(property_.value)
        return TextEncodingSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            selected=profile,
            property_reports=suggestion_property_reports(
                [property_.value for property_ in request.requested], honoured
            ),
        )


__all__ = ["MariaDBTextEncodingSuggestionMixin"]
