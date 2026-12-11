# src/rhosocial/activerecord/backend/impl/mariadb/cli/explain.py
"""explain subcommand - MariaDB adapter for the shared backend CLI.

The shared ``rhosocial.activerecord.backend.cli.explain`` owns the command,
input modes, explainability checks and exit codes. This module supplies the
MariaDB connection flags and backend factories.

MariaDB's grammar takes ``EXPLAIN [FORMAT=JSON|TRADITIONAL]`` and profiles
with ``ANALYZE [FORMAT=JSON|TRADITIONAL]``; ``--analyze`` renders the latter.
The shared command still offers the PostgreSQL-style option words; this
backend's dialect refuses them by name when they reach SQL generation, so no
option is silently dropped.
"""

from __future__ import annotations

import argparse
from typing import Any

from rhosocial.activerecord.backend.cli import explain as explain_cli
from rhosocial.activerecord.backend.impl.mariadb.backend import MariaDBBackend
from rhosocial.activerecord.backend.impl.mariadb.backend.async_backend import (
    AsyncMariaDBBackend,
)

from .connection import add_connection_args, resolve_connection_config_from_args

__all__ = ["MariaDBExplainCliAdapter", "create_parser", "handle"]


class MariaDBExplainCliAdapter:
    """MariaDB's half of the shared explain command."""

    def add_connection_args(self, parser: argparse.ArgumentParser) -> None:
        """Add the MariaDB connection flags to *parser*."""
        add_connection_args(parser)

    def open_sync_backend(self, args: argparse.Namespace) -> Any:
        """Return an unconnected MariaDB backend for *args*."""
        return MariaDBBackend(
            connection_config=resolve_connection_config_from_args(args)
        )

    def open_async_backend(self, args: argparse.Namespace) -> Any:
        """Return an unconnected asynchronous MariaDB backend for *args*."""
        return AsyncMariaDBBackend(
            connection_config=resolve_connection_config_from_args(args)
        )


_ADAPTER = MariaDBExplainCliAdapter()


def create_parser(subparsers):
    """Register the shared ``explain`` command with the MariaDB adapter."""
    return explain_cli.register(subparsers, _ADAPTER)


def handle(args):
    """Run one ``explain`` command and translate its exit code to the shell."""
    explain_cli.run_or_exit(args, _ADAPTER)
