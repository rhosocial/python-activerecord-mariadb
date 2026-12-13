# src/rhosocial/activerecord/backend/impl/mariadb/cli/info.py
"""MariaDB's adapter for the shared backend ``info`` command.

The vocabulary, section selection, rendering and exit codes live in
:mod:`rhosocial.activerecord.backend.cli.info`; this module supplies the
MariaDB answers: connection flags from :mod:`.connection`, a
``MariaDBBackend`` factory that connects only when the caller named a
database, the capability protocol families this backend displays, and
MariaDB's own protocols.
"""

from __future__ import annotations

import argparse
from typing import Any, Dict, List, Tuple

from rhosocial.activerecord.backend.cli import info as info_cli
from rhosocial.activerecord.backend.dialect.protocols import (
    AdvancedGroupingSupport,
    ArraySupport,
    CTESupport,
    DataProfileIntrospectionSupport,
    DdlExtractionIntrospectionSupport,
    ExplainSupport,
    FilterClauseSupport,
    GeneratedColumnSupport,
    GraphSupport,
    ILIKESupport,
    IndexObjectSupport,
    JoinSupport,
    JSONSupport,
    LateralJoinSupport,
    LockingSupport,
    MergeSupport,
    NamespaceSupport,
    OperationalStatsIntrospectionSupport,
    OrderedSetAggregationSupport,
    QualifyClauseSupport,
    ReturningSupport,
    RoutineObjectSupport,
    SequenceObjectSupport,
    SetOperationSupport,
    StructureIntrospectionSupport,
    TableObjectSupport,
    TemporalTableSupport,
    TriggerObjectSupport,
    TruncateSupport,
    UpsertSupport,
    ViewObjectSupport,
    WindowFunctionSupport,
)
from rhosocial.activerecord.backend.impl.mariadb.backend import MariaDBBackend
from rhosocial.activerecord.backend.impl.mariadb.protocols import (
    MariaDBCTESupport,
    MariaDBFullTextSearchSupport,
    MariaDBIntersectExceptSupport,
    MariaDBJSONFunctionSupport,
    MariaDBReturningSupport,
    MariaDBSequenceSupport,
    MariaDBSystemVersioningSupport,
    MariaDBWindowFunctionSupport,
)
from rhosocial.activerecord.logging.defaults import get_logger

from .connection import (
    add_connection_args,
    add_version_arg,
    create_backend,
    resolve_connection_config_from_args,
)

logger = get_logger("rhosocial.activerecord.backend.mariadb.cli.info")

#: The version a backend with no live server describes itself as.
DEFAULT_VERSION: Tuple[int, int, int] = (10, 11, 0)

#: Protocol family groups for display. MariaDB's own protocols are not listed
#: here: the shared command appends them under ``MariaDB-specific``.
PROTOCOL_FAMILY_GROUPS: Dict[str, List[type]] = {
    "Query Features": [
        WindowFunctionSupport,
        CTESupport,
        FilterClauseSupport,
        SetOperationSupport,
        AdvancedGroupingSupport,
    ],
    "JOIN Support": [JoinSupport, LateralJoinSupport],
    "Data Types": [JSONSupport, ArraySupport],
    "DML Features": [
        ReturningSupport,
        UpsertSupport,
        MergeSupport,
        OrderedSetAggregationSupport,
    ],
    "Transaction & Locking": [LockingSupport, TemporalTableSupport],
    "Query Analysis": [ExplainSupport, GraphSupport, QualifyClauseSupport],
    "DDL - Table": [TableObjectSupport, TruncateSupport, GeneratedColumnSupport],
    "DDL - View": [ViewObjectSupport],
    "DDL - Namespace & Index": [NamespaceSupport, IndexObjectSupport],
    "DDL - Sequence & Trigger": [
        SequenceObjectSupport,
        TriggerObjectSupport,
        RoutineObjectSupport,
    ],
    # Introspection is four protocols, not one: core split the single old
    # aggregate into families, and each family is its own column so a
    # dialect that answers declaration but not operational statistics
    # reads as exactly that. The async twins declare the same probes and
    # are left out of the display, which asks about one dialect instance.
    "Introspection - Structure": [StructureIntrospectionSupport],
    "Introspection - Operational Stats": [OperationalStatsIntrospectionSupport],
    "Introspection - Data Profile": [DataProfileIntrospectionSupport],
    "Introspection - DDL Extraction": [DdlExtractionIntrospectionSupport],
    "String Matching": [ILIKESupport],
}

#: MariaDB's own capability protocols, printed as the ``MariaDB-specific``
#: family.
VENDOR_PROTOCOLS: Tuple[type, ...] = (
    MariaDBSequenceSupport,
    MariaDBReturningSupport,
    MariaDBIntersectExceptSupport,
    MariaDBSystemVersioningSupport,
    MariaDBJSONFunctionSupport,
    MariaDBFullTextSearchSupport,
    MariaDBWindowFunctionSupport,
    MariaDBCTESupport,
)


class _OfflineMariaDBBackend(MariaDBBackend):
    """A MariaDB backend that describes itself without opening a connection.

    The shared command calls ``introspect_and_adapt()`` unconditionally and
    treats a failure as "no live server". Left unmodified, a ``MariaDBBackend``
    would connect to the default host even when the caller named no database,
    so the offline form short-circuits that probe and the live version read.
    """

    def introspect_and_adapt(self) -> None:
        if self._connection is None:
            return
        super().introspect_and_adapt()

    def get_server_version(self) -> Tuple[int, int, int]:
        if self._connection is None:
            return (0, 0, 0)
        return super().get_server_version()


def _offline_backend(args: argparse.Namespace) -> Any:
    """Build an unconnected backend carrying *args*' connection identity."""
    version = info_cli._parse_version(
        getattr(args, "version", None) or ".".join(str(part) for part in DEFAULT_VERSION)
    )
    try:
        config = resolve_connection_config_from_args(args)
        return _OfflineMariaDBBackend(connection_config=config, version=version)
    except Exception:  # noqa: BLE001 -- a named connection that cannot load is still describable
        return _OfflineMariaDBBackend(version=version)


class MariaDBInfoCliAdapter:
    """What the shared info command needs from the MariaDB backend."""

    def add_connection_args(self, parser: argparse.ArgumentParser) -> None:
        """Add MariaDB connection flags to *parser*."""
        add_connection_args(parser)

    def open_backend(self, args: argparse.Namespace) -> Any:
        """Return a backend for *args*.

        A database (or a named connection) is an explicit request to ask a
        server, so the backend connects and introspects. Without one the
        command stays offline and describes the dialect the flags simulate;
        a connection that fails falls back to the same description.
        """
        if getattr(args, "named_connection", None) or getattr(args, "database", None):
            try:
                return create_backend(args)
            except Exception as error:  # noqa: BLE001 -- offline info is a legitimate answer
                logger.warning("Could not connect to database for introspection: %s", error)
                logger.warning("Using default values for dialect information.")
        return _offline_backend(args)

    def protocol_families(self) -> Dict[str, List[type]]:
        return PROTOCOL_FAMILY_GROUPS

    def vendor_protocols(self) -> List[type]:
        return list(VENDOR_PROTOCOLS)

    def version_arg(self, parser: argparse.ArgumentParser) -> None:
        add_version_arg(parser)


ADAPTER = MariaDBInfoCliAdapter()


def create_parser(subparsers: Any) -> argparse.ArgumentParser:
    """Register the ``info`` command."""
    return info_cli.register(subparsers, ADAPTER)


def handle(args: argparse.Namespace) -> None:
    """Handle one ``info`` invocation."""
    code = info_cli.run(args, ADAPTER)
    if code:
        raise SystemExit(code)


__all__ = [
    "ADAPTER",
    "DEFAULT_VERSION",
    "MariaDBInfoCliAdapter",
    "PROTOCOL_FAMILY_GROUPS",
    "VENDOR_PROTOCOLS",
    "create_parser",
    "handle",
]
