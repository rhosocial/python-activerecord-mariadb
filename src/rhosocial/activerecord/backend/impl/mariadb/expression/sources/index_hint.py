# src/rhosocial/activerecord/backend/impl/mariadb/expression/sources/index_hint.py
"""MariaDB old-style index hints attached to a table reference.

MariaDB's grammar for a table reference is::

    tbl_name [[AS] alias] [index_hint_list]

    index_hint_list:
        index_hint [, index_hint] ...

    index_hint:
        USE|FORCE|IGNORE INDEX|KEY [FOR {JOIN|ORDER BY|GROUP BY}] (index_list)

    index_list:
        index_name [, index_name] ... | PRIMARY

This module owns the first phase only: the hints written after a table
reference. MariaDB 12.1's index-level optimizer hints
(``/*+ INDEX(t idx) */``, the MySQL 8 spelling) are a different construct and
are deliberately absent here.

**Why the scope has no default.** MariaDB and MySQL read an omitted ``FOR``
differently: on MariaDB the hint applies to the ``JOIN`` scope only, while
MySQL applies it to every scope. A node that let ``scope`` default would
therefore emit one string meaning two different queries depending on which
server ran it, and the caller could not say which one it asked for. MariaDB's
default spelling expresses one scope, never all three, so :class:`MariaDBIndexHint`
requires ``scope`` explicitly and has no scope-less ("all scopes") form at all.

**Why ``PRIMARY`` is a flag.** ``PRIMARY`` is a keyword inside ``index_list``,
not an index name, so it is never quoted and never travels as a string: a name
spelled ``PRIMARY`` would render as a quoted identifier naming some index
literally called that, which is not the primary key. The dataclass refuses such
a name and points at :attr:`MariaDBIndexHint.primary_key` instead.

**Why an empty index list is refused.** ``USE INDEX ()`` (and ``FORCE`` /
``IGNORE`` spelled the same way) is MySQL's way of telling the optimiser to use
no index at all. The empty list is the payload of that trick, and a node built
from it would read as "no hints collected yet" rather than "use no index". This
phase does not express that trick, so the construction is refused by name.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.expression.objects.base import SchemaObject
from rhosocial.activerecord.backend.expression.sources.relation import NamedRelationRef

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.dialect import SQLDialectBase
    from rhosocial.activerecord.backend.expression.query_parts.partition_selection import (
        PartitionSelection,
    )

__all__ = [
    "MariaDBIndexHintAction",
    "MariaDBIndexHintScope",
    "MariaDBIndexHint",
    "MariaDBIndexHintedRelationRef",
]


class MariaDBIndexHintAction(str, Enum):
    """The verb an old-style index hint carries.

    A closed set, so it takes an enum with a ``str`` base and ``__str__``
    pinned to ``str.__str__``: the member *is* the word it carries, which is
    what an artifact writes down.
    """

    #: A member *is* the word it carries (org rules §11.3).
    __str__ = str.__str__

    USE = "USE"
    FORCE = "FORCE"
    IGNORE = "IGNORE"


class MariaDBIndexHintScope(str, Enum):
    """Which optimisation scope an old-style index hint applies to.

    ``FOR`` is mandatory in this node -- see the module docstring for the
    MariaDB/MySQL divergence that makes a default unsafe.
    """

    #: A member *is* the word it carries (org rules §11.3).
    __str__ = str.__str__

    JOIN = "JOIN"
    ORDER_BY = "ORDER BY"
    GROUP_BY = "GROUP BY"


@dataclass(frozen=True)
class MariaDBIndexHint:
    """One ``USE|FORCE|IGNORE INDEX FOR ... (index_list)`` hint.

    Attributes:
        action: The verb -- one of :class:`MariaDBIndexHintAction`. A member,
            or the word itself in any case.
        scope: The ``FOR`` clause -- one of :class:`MariaDBIndexHintScope`. A
            member, or the word itself in any case. Mandatory: MariaDB applies
            an omitted ``FOR`` to ``JOIN`` while MySQL applies it to every
            scope, so the node never leaves the choice to the server.
        indexes: The named indexes, as a sequence of non-empty names. Stored
            as a tuple. ``PRIMARY`` is not a name here -- see ``primary_key``.
        primary_key: Whether the list names the primary key. Rendered as the
            bare ``PRIMARY`` keyword and never quoted. May be combined with
            named indexes: both are entries of the same ``index_list``.
    """

    action: MariaDBIndexHintAction
    scope: MariaDBIndexHintScope
    indexes: Tuple[str, ...] = ()
    primary_key: bool = False

    def __post_init__(self) -> None:
        """Normalise the two closed sets and refuse an unusable index list.

        Raises:
            ValueError: ``action`` or ``scope`` names no legal member, an
                index name is blank or carries surrounding whitespace, a name
                is spelled ``PRIMARY``, or the list is empty while
                ``primary_key`` is ``False`` (the ``INDEX ()`` form).
            TypeError: ``indexes`` is not a sequence, one of its entries is
                not a ``str``, or ``primary_key`` is not a ``bool``.
        """
        object.__setattr__(
            self, "action", self.as_member(MariaDBIndexHintAction, self.action, "action")
        )
        object.__setattr__(
            self, "scope", self.as_member(MariaDBIndexHintScope, self.scope, "scope")
        )

        if not isinstance(self.primary_key, bool):
            raise TypeError(
                "MariaDBIndexHint.primary_key must be a bool, got "
                f"{type(self.primary_key).__name__}"
            )

        indexes = self.indexes
        if isinstance(indexes, str) or not isinstance(indexes, (list, tuple)):
            raise TypeError(
                "MariaDBIndexHint.indexes must be a sequence of index names, "
                f"got {type(indexes).__name__}; a single name belongs in a "
                "one-element list"
            )

        normalised: List[str] = []
        for index in indexes:
            if not isinstance(index, str):
                raise TypeError(
                    "MariaDBIndexHint.indexes must contain str names, got "
                    f"{type(index).__name__}"
                )
            name = index.strip()
            if not name:
                raise ValueError(
                    "MariaDBIndexHint.indexes must not contain a blank name; "
                    "an empty index list is not expressible here"
                )
            if name != index:
                raise ValueError(
                    "MariaDBIndexHint.indexes must not carry surrounding "
                    f"whitespace ({index!r}); a name is the identifier itself"
                )
            if name.upper() == "PRIMARY":
                raise ValueError(
                    "PRIMARY is the primary-key keyword inside an index list, "
                    "not an index name; pass primary_key=True instead of "
                    'including "PRIMARY" in indexes'
                )
            normalised.append(name)

        if not normalised and not self.primary_key:
            raise ValueError(
                "MariaDBIndexHint needs at least one index: pass primary_key="
                "True or name an index. The empty index list -- USE INDEX (), "
                "FORCE INDEX () or IGNORE INDEX (), MySQL's 'use no index' "
                "trick -- is not expressible through this node."
            )

        object.__setattr__(self, "indexes", tuple(normalised))

    @staticmethod
    def as_member(enum_type: Any, value: Any, field_name: str) -> Any:
        """Read a closed-set member from a member or from its word.

        Args:
            enum_type: The enum the field takes its values from.
            value: A member of *enum_type*, or the member's word in any case.
            field_name: The field being read, for the refusal's wording.

        Returns:
            The member *value* names.

        Raises:
            ValueError: *value* is neither a member nor one of the enum's
                words.
        """
        if isinstance(value, enum_type):
            return value
        if isinstance(value, str):
            word = value.strip().upper()
            for member in enum_type:
                if member.value == word:
                    return member
        legal = ", ".join(member.value for member in enum_type)
        raise ValueError(
            f"{field_name} must be a {enum_type.__name__} member or one of "
            f"{legal} (case-insensitive), got {value!r}"
        )

    @staticmethod
    def for_every_scope(
        action: MariaDBIndexHintAction,
        indexes: Sequence[str],
        primary_key: bool = False,
    ) -> Tuple["MariaDBIndexHint", ...]:
        """One hint per scope, for an action that should apply to all three.

        MariaDB's omitted ``FOR`` means ``JOIN`` only, so applying one action
        to ``JOIN``, ``ORDER BY`` and ``GROUP BY`` takes three hints rather
        than one scope-less hint. This builds them from the same payload so the
        three cannot drift apart.

        Args:
            action: The verb every hint carries.
            indexes: The named indexes every hint carries.
            primary_key: Whether every hint names the primary key.

        Returns:
            A three-tuple in ``JOIN``, ``ORDER BY``, ``GROUP BY`` order.
        """
        return tuple(
            MariaDBIndexHint(
                action=action,
                scope=scope,
                indexes=indexes,
                primary_key=primary_key,
            )
            for scope in MariaDBIndexHintScope
        )


class MariaDBIndexHintedRelationRef(NamedRelationRef):
    """A table reference that carries old-style index hints after its alias.

    ``NamedRelationRef`` says which relation a query reads; this class adds the
    ``index_hint_list`` that follows the alias in MariaDB's grammar. It is a
    derived node rather than a flag on the core class: the hints change the
    rendered SQL and travel as their own artifact field, so the class identity
    narrows with the signature (org rules §4.2).

    Attributes:
        index_hints: The hints, in the order the caller wrote them. Stored as
            a tuple after construction; duplicates are allowed because a list
            may legitimately repeat one hint.
    """

    __slots__ = ("index_hints",)

    @property
    def format_method(self) -> str:
        """The dialect formatting method that renders this reference."""
        return "format_mariadb_index_hinted_relation"

    def __init__(
        self,
        dialect: "SQLDialectBase",  # noqa: F821
        relation: SchemaObject,
        temporal_options: Optional[Dict[str, Any]] = None,
        alias: Optional[str] = None,
        alias_need_quote: bool = True,
        partition: Optional["PartitionSelection"] = None,
        *,
        index_hints: Optional[List[MariaDBIndexHint]] = None,
    ) -> None:
        """Point this reference at a relation and attach its index hints.

        Args:
            dialect: The dialect that will render this reference.
            relation: The relation being read, as a schema object.
            temporal_options: Engine-specific time-travel clauses, or ``None``.
            alias: Name this source is known by inside the query. MariaDB
                renders the hints after the alias, so a hinted reference
                without one is still valid SQL.
            alias_need_quote: Whether the alias is quoted when rendered.
            partition: Explicit partition selection, or ``None``.
            index_hints: The hints MariaDB writes after the table reference.

        Raises:
            ValueError: ``index_hints`` is ``None`` or empty (a reference
                without hints is a plain ``NamedRelationRef``), or one list
                mixes ``USE`` with ``FORCE`` -- MariaDB refuses that
                combination the same way MySQL does. ``USE`` with ``IGNORE``
                and ``FORCE`` with ``IGNORE`` are accepted.
            TypeError: ``index_hints`` is not a list, or holds something other
                than a :class:`MariaDBIndexHint`.
        """
        if index_hints is None:
            raise ValueError(
                "index_hints is required: a table reference carrying no hint "
                "is a NamedRelationRef, not a hinted reference"
            )
        if not isinstance(index_hints, (list, tuple)):
            raise TypeError(
                "MariaDBIndexHintedRelationRef.index_hints must be a list of "
                f"MariaDBIndexHint, got {type(index_hints).__name__}"
            )
        hints: Tuple[MariaDBIndexHint, ...] = tuple(index_hints)
        if not hints:
            raise ValueError(
                "index_hints must hold at least one hint; an empty list "
                "expresses no index_hint_list"
            )
        for hint in hints:
            if not isinstance(hint, MariaDBIndexHint):
                raise TypeError(
                    "index_hints must contain MariaDBIndexHint instances, "
                    f"got {type(hint).__name__}"
                )
        actions = {hint.action for hint in hints}
        if MariaDBIndexHintAction.USE in actions and MariaDBIndexHintAction.FORCE in actions:
            # The server refuses the combination: MariaDB's manual states the
            # same rule MySQL 8.4 §10.9.4 states -- USE and FORCE cannot be
            # mixed in one index_hint_list. Two opposite pressures are not a
            # request the server can honour, so it is refused here, by name.
            raise ValueError(
                "an index_hint_list cannot mix USE with FORCE: the server "
                "refuses that combination. USE together with IGNORE, and "
                "FORCE together with IGNORE, are both accepted."
            )

        super().__init__(
            dialect,
            relation=relation,
            temporal_options=temporal_options,
            alias=alias,
            alias_need_quote=alias_need_quote,
            partition=partition,
        )
        self.index_hints = hints
