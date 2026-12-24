# src/rhosocial/activerecord/backend/impl/mariadb/backend/async_backend.py
"""Asynchronous MariaDB-specific implementation of the AsyncStorageBackend.

This module provides the concrete async implementation for interacting with
MariaDB databases, handling connections, queries, transactions, and type
adaptations tailored for MariaDB's specific behaviors and SQL dialect.
"""

import asyncio
import logging
import time
import mariadb
from typing import List, Optional, Tuple, Any

from rhosocial.activerecord.backend.base import (
    AsyncStorageBackend,
    ensure_reconnect_allowed,
    retry_allowed,
)
from rhosocial.activerecord.backend.base.execution_logging import (
    log_batch_start,
    log_batch_summary,
    log_execution_error,
)
from rhosocial.activerecord.backend.errors import (
    ConnectionError,
    DatabaseError,
    OperationalError,
    TransactionError,
)
from rhosocial.activerecord.backend.options import ExecutionOptions, StatementType
from rhosocial.activerecord.backend.result import QueryResult
from rhosocial.activerecord.backend.introspection.backend_mixin import IntrospectorBackendMixin
from rhosocial.activerecord.backend.explain import AsyncExplainBackendMixin
from rhosocial.activerecord.logging.redaction import unwrap_sensitive

from ..config import MariaDBConnectionConfig
from ..dialect import MariaDBDialect
from ..expression.introspection.status import MariaDBVersionQuery
from ..async_transaction import AsyncMariaDBTransactionManager
from ..mixins import AsyncMariaDBConcurrencyMixin, MariaDBBackendMixin
from .backend import _SERVER_PARAMETERS_QUERY, _UNSCOPED_PARAMETERS


def _async_connect():
    """The connector's async entry point, or an ImportError naming the driver.

    MariaDB Connector/Python 2.0 exposes the async API as
    ``mariadb.asyncConnect``; the 1.1 line exposed it as ``mariadb.aio``. The
    attribute is read directly and a driver without it fails here with an
    explanation, rather than later with a bare AttributeError.
    """
    try:
        return mariadb.asyncConnect
    except AttributeError as error:
        raise ImportError(
            "The async MariaDB backend needs mariadb 2.0, which provides "
            "asyncConnect. Install it with: pip install "
            "'mariadb>=2.0.0rc2'. Note that 1.1 exposed the async API as "
            "mariadb.aio instead."
        ) from error


class AsyncMariaDBBackend(
    AsyncExplainBackendMixin,
    MariaDBBackendMixin,
    IntrospectorBackendMixin,
    AsyncMariaDBConcurrencyMixin,
    AsyncStorageBackend,
):
    """Asynchronous MariaDB-specific backend implementation.

    This backend uses the mariadb connector's native async support, provided by
    Connector/Python 2.0 through ``mariadb.asyncConnect``.
    """

    # Sync and async backends share one library logger name.
    _logger_name = "rhosocial.activerecord.backend.mariadb"

    def __init__(self, **kwargs):
        """Initialize async MariaDB backend with connection configuration.

        Args:
            version: Expected MariaDB server version tuple (major, minor, patch).
                     Used for dialect and type adapter initialization.
                     Defaults to (10, 5, 0). Can be passed as 'version' in kwargs.
        """
        version = kwargs.pop('version', None) or (10, 5, 0)

        connection_config = kwargs.get('connection_config')

        if connection_config is None:
            config_params = {}
            mariadb_specific_params = [
                'host', 'port', 'database', 'username', 'password',
                'charset', 'collation', 'timezone', 'version',
                'pool_size', 'pool_timeout', 'pool_name',
                'ssl_ca', 'ssl_cert', 'ssl_key',
                'ssl_verify_cert', 'ssl_verify_identity',
                'log_queries', 'log_level',
                'autocommit', 'init_command',
                'connect_timeout', 'read_timeout', 'write_timeout',
                'ssl_disabled', 'socket_timeout', 'reconnect',
            ]

            for param in mariadb_specific_params:
                if param in kwargs:
                    config_params[param] = kwargs[param]

            if 'charset' not in config_params:
                config_params['charset'] = 'utf8mb4'
            if 'autocommit' not in config_params:
                config_params['autocommit'] = False
            if 'host' not in config_params:
                config_params['host'] = 'localhost'
            if 'port' not in config_params:
                config_params['port'] = 3306

            kwargs['connection_config'] = MariaDBConnectionConfig(**config_params)

        super().__init__(**kwargs)

        self._version = version
        self._dialect = None
        self._transaction_manager = AsyncMariaDBTransactionManager(self, self.logger)
        # Serialises connect/disconnect/reconnect/ping across tasks. Created
        # lazily: on Python 3.9 an asyncio.Lock() binds to the thread's current
        # event loop, and a backend may be constructed before one exists.
        self._connection_lock: Optional[asyncio.Lock] = None
        # True while connect() initialises the session: the freshly opened
        # connection needs no liveness probe, and probing there would try to
        # take the lock its own caller already holds.
        self._connecting = False

        self._register_mariadb_adapters()

        self.log(logging.DEBUG, "AsyncMariaDBBackend initialized")

    async def executescript(self, sql_script: str) -> None:
        """Execute a multi-statement SQL script asynchronously.

        MariaDB accepts the whole script in a single execute(), which keeps
        BEGIN...END blocks in triggers, procedures and functions intact.

        Args:
            sql_script: SQL script with statements separated by semicolons.
        """
        self.log(logging.DEBUG, "Executing SQL script")
        start_time = time.perf_counter()

        try:
            if not self._connection:
                self.log(logging.DEBUG, "No active connection, establishing new connection")
                await self.connect()

            cursor = self._cursor or await self._get_cursor()

            await cursor.execute(sql_script)

            # Consume every result set; nextset is synchronous in 2.0
            while cursor.nextset():
                pass

            duration = time.perf_counter() - start_time
            self.log(logging.DEBUG, f"SQL script executed successfully, duration={duration:.3f}s")
        except Exception as e:
            self.log(
                logging.DEBUG,
                f"Error executing SQL script, exception will be re-raised: {str(e)}",
            )
            self._handle_error(e)

    def _parse_explain_result(self, raw_rows, sql, duration):
        """Parse EXPLAIN result into MariaDB's typed result.

        Same contract as the synchronous method, implemented independently:
        a single ``EXPLAIN``/``ANALYZE`` text cell is preserved raw with the
        plan's shape recorded in ``plan_format``, instead of being forced
        through the tabular row type.
        """
        from ..explain import MariaDBExplainResult

        return MariaDBExplainResult.from_raw_rows(raw_rows, sql, duration)

    def _create_introspector(self) -> Any:
        """Create an AsyncMariaDBIntrospector backed by an AsyncIntrospectorExecutor."""
        from rhosocial.activerecord.backend.introspection.executor import AsyncIntrospectorExecutor
        from ..introspection import AsyncMariaDBIntrospector

        return AsyncMariaDBIntrospector(self, AsyncIntrospectorExecutor(self))

    async def introspect_and_adapt(self) -> None:
        """Introspect backend and adapt to actual server capabilities.

        This method ensures a connection exists, queries the actual MariaDB
        server version, and updates the backend's internal state accordingly.
        """
        if not self._connection:
            await self.connect()
        actual_version = await self.get_server_version()
        if self._version != actual_version:
            self._version = actual_version
            self._dialect = MariaDBDialect(actual_version)
            self._register_mariadb_adapters()
            self.log(logging.INFO, f"Adapted to MariaDB server version {actual_version}")
        await self._record_server_parameters()

    async def _record_server_parameters(self) -> None:
        """Record the session variables the dialect answers from.

        Same contract as the synchronous method: the values belong to the
        session, so they are read once here rather than guessed from the
        version, and a variable the server scopes globally only is read
        without a scope instead of being left to a default.
        """
        if self._dialect is None:
            return
        try:
            rows = (await self.execute(_SERVER_PARAMETERS_QUERY, ())).data
        except Exception as error:  # noqa: BLE001 - reported, then left unrecorded
            self.log(
                logging.WARNING,
                f"could not read the MariaDB session variables: {error}",
            )
            return
        recorded = {row["Variable_name"]: row["Value"] for row in rows}
        for name in _UNSCOPED_PARAMETERS:
            if name in recorded:
                continue
            try:
                value = (await self.execute(f"SELECT @@{name} AS value", ())).data[0]["value"]
            except Exception as error:  # noqa: BLE001 - reported, left unrecorded
                self.log(
                    logging.WARNING,
                    f"could not read @@{name} on this server: {error}",
                )
                continue
            recorded[name] = str(value)
        self._dialect.set_server_parameters(recorded)

    @property
    def transaction_manager(self) -> AsyncMariaDBTransactionManager:
        """Get the MariaDB async transaction manager, creating it on demand.

        ``disconnect()`` discards the manager together with the connection it
        belonged to, so the next transaction starts from a clean one.
        """
        if self._transaction_manager is None:
            self._transaction_manager = AsyncMariaDBTransactionManager(self, self.logger)
        self._transaction_manager._connection = self._connection
        return self._transaction_manager

    def _lock(self) -> asyncio.Lock:
        """The connection lock, created inside the running loop."""
        if self._connection_lock is None:
            self._connection_lock = asyncio.Lock()
        return self._connection_lock

    async def connect(self):
        """Establish async connection to MariaDB database.

        Requires Connector/Python 2.0, which exposes the async API as
        ``mariadb.asyncConnect``.
        """
        async with self._lock():
            await self._connect_locked()

    async def _connect_locked(self):
        """Open the connection; the caller holds ``_connection_lock``."""
        if self._connection is not None:
            # Two tasks that both saw "no connection" must not each open one.
            return

        _async_connect()

        self._connecting = True
        try:
            await self._connect_mariadb_async()
        finally:
            self._connecting = False

    async def _connect_mariadb_async(self):
        """Connect using mariadb async connector."""
        async_connect = _async_connect()
        try:
            conn_params = self.config.get_connection_params()

            self._connection = await async_connect(**conn_params)

            config = self.config
            init_command = (
                config.init_command
                if isinstance(config, MariaDBConnectionConfig)
                else None
            )
            if init_command:
                cursor = self._connection.cursor()
                await cursor.execute(init_command)
                await cursor.close()

            self.log(
                logging.INFO,
                f"Connected to MariaDB database: "
                f"{self.config.host}:{self.config.port}/{self.config.database}"
            )
            await self._fetch_concurrency_hint()
            await self.introspect_and_adapt()
        except mariadb.Error as e:
            self.log(logging.DEBUG, f"Failed to connect to MariaDB database: {str(e)}")
            raise ConnectionError(f"Failed to connect to MariaDB: {str(e)}") from e

    async def disconnect(self):
        """Close async connection to MariaDB database."""
        async with self._lock():
            await self._disconnect_locked()

    async def _disconnect_locked(self):
        """Close the connection; the caller holds ``_connection_lock``.

        An active transaction is rolled back first. The connection object and
        the transaction manager are cleared in ``finally`` even when that
        rollback fails (the usual case when the session already died): keeping
        a dead connection installed would let the next statement run outside
        the caller's transaction.
        """
        connection = self._connection
        manager = self._transaction_manager
        if connection is None:
            self._connection = None
            self._cursor = None
            self._transaction_manager = None
            self.log(logging.DEBUG, "Disconnect called on already closed connection")
            return

        self.log(logging.INFO, "Disconnecting from MariaDB database")
        try:
            if manager is not None and manager.is_active:
                self.log(logging.WARNING, "Active transaction detected during disconnect, rolling back")
                try:
                    await manager.rollback()
                except Exception as exc:  # noqa: BLE001 - the close must still run
                    self.log(
                        logging.WARNING,
                        f"Rollback during disconnect failed; the transaction outcome is "
                        f"unknown and the manager is discarded: {exc}",
                    )
            await connection.close()
            self.log(logging.INFO, "Disconnected from MariaDB database")
        except Exception as e:
            self.log(logging.DEBUG, f"Error during disconnect: {str(e)}")
            raise OperationalError(f"Error during MariaDB disconnect: {str(e)}") from e
        finally:
            self._connection = None
            self._cursor = None
            self._transaction_manager = None

    async def _get_cursor(self):
        """Get a database cursor, ensuring the connection is alive.

        Mirrors the synchronous pre-ping: a dead idle session is replaced
        transparently, but never while a transaction owns it (the guard raises
        ``ConnectionLostError`` instead).
        """
        if not self._connection:
            await self.connect()
            return self._connection.cursor()

        if not self._connecting:
            try:
                probe = self._connection.cursor()
                try:
                    await probe.execute(*self._liveness_probe())
                finally:
                    await probe.close()
            except (mariadb.Error, OSError, BrokenPipeError) as error:
                self.log(logging.DEBUG, "Connection lost, reconnecting...")
                ensure_reconnect_allowed(self, "reconnect after a lost connection")
                if not await self._reconnect():
                    raise ConnectionError(
                        "Failed to reconnect to MariaDB after the connection was lost"
                    ) from error

        return self._connection.cursor()

    async def execute_many(
        self,
        sql: str,
        params_list: List[Tuple],
        *,
        options: Optional[ExecutionOptions] = None,
    ) -> QueryResult:
        """Execute the same SQL statement multiple times asynchronously.

        Each parameter set is executed through the shared error mapper, so
        deadlocks and lock waits keep their semantic type. Auto-commit runs
        before the result is returned, and a failing ``cursor.close()`` in the
        cleanup path is logged instead of replacing the error being raised.
        """
        if options is None:
            options = ExecutionOptions(stmt_type=StatementType.DML)
        params_list = [unwrap_sensitive(params) for params in params_list]
        log_batch_start(self, sql, params_list, options)
        start_time = time.perf_counter()

        if not self._connection:
            self.log(logging.DEBUG, "No active connection, establishing new connection")
            await self.connect()

        cursor = None
        try:
            cursor = await self._get_cursor()

            affected_rows = 0
            for params in params_list:
                await cursor.execute(sql, params)
                affected_rows += cursor.rowcount

            duration = time.perf_counter() - start_time
            log_batch_summary(self, sql, params_list, affected_rows, duration, options)

            # Batch DML is only successful once it is committed.
            await self._handle_auto_commit_if_needed()
            return QueryResult(
                affected_rows=affected_rows,
                data=None,
                duration=duration
            )

        except Exception as e:
            log_execution_error(self, e, options)
            if isinstance(e, DatabaseError):
                raise
            await self._handle_error(e)
            raise DatabaseError(str(e)) from e
        finally:
            if cursor:
                try:
                    await cursor.close()
                except Exception as close_error:
                    # Cleanup must never replace the exception in flight.
                    self.log(
                        logging.DEBUG,
                        f"Ignoring cursor close error: {str(close_error)}",
                    )

    async def get_server_version(self) -> tuple:
        """Get MariaDB server version asynchronously."""
        if not self._connection:
            await self.connect()

        cursor = None
        try:
            cursor = await self._get_cursor()
            await cursor.execute(*MariaDBVersionQuery(self.dialect).to_sql())
            version_row = await cursor.fetchone()
            version_str = version_row[0] if version_row else "10.5.0"

            # Strip the vendor suffix: "13.1.1-MariaDB-ubu2604" -> "13.1.1".
            version_clean = version_str.split('-')[0]

            version_parts = version_clean.split('.')

            major = int(version_parts[0]) if len(version_parts) > 0 else 10
            minor = int(version_parts[1]) if len(version_parts) > 1 else 5
            patch = int(version_parts[2]) if len(version_parts) > 2 else 0

            version_tuple = (major, minor, patch)

            self.log(logging.INFO, f"MariaDB server version: {major}.{minor}.{patch}")
            return version_tuple
        except Exception as e:
            self.log(logging.WARNING, f"Could not determine MariaDB version: {str(e)}, defaulting to 10.5.0")
            return (10, 5, 0)
        finally:
            if cursor:
                await cursor.close()

    async def ping(self, reconnect: bool = True) -> bool:
        """Test the MariaDB connection and optionally reconnect.

        Args:
            reconnect: If True, attempt to reconnect when the connection is dead.

        Returns:
            True if the connection answered, or was successfully reconnected.

        Raises:
            ConnectionLostError: If a reconnect is needed while a transaction
                is active. The transaction owns the connection; replacing it
                would split the caller's work across two sessions.
        """
        if not self._connection:
            self.log(logging.DEBUG, "No active connection during ping")
            if not reconnect:
                return False
            ensure_reconnect_allowed(self, "ping")
            try:
                self.log(logging.INFO, "Reconnecting during ping")
                await self.connect()
                return True
            except ConnectionError as e:
                self.log(logging.WARNING, f"Reconnection failed during ping: {str(e)}")
                return False

        try:
            self.log(logging.DEBUG, "Testing the connection with a liveness probe")
            cursor = self._connection.cursor()
            try:
                await cursor.execute(*self._liveness_probe())
                await cursor.fetchone()
            finally:
                await cursor.close()
            return True
        except Exception as e:
            self.log(logging.WARNING, f"MariaDB connection ping failed: {str(e)}")
            if not reconnect:
                return False
            # Raises ConnectionLostError instead of returning False when a
            # transaction owns the connection.
            if await self._reconnect():
                return True
            self.log(logging.WARNING, "Failed to reconnect")
            return False

    async def _reconnect(self) -> bool:
        """Attempt to reconnect to the MariaDB server asynchronously.

        Returns:
            True if reconnection was successful, False otherwise.

        Raises:
            ConnectionLostError: If a transaction owns the connection.
        """
        stale = self._connection
        async with self._lock():
            # Another task may have replaced the connection while this one
            # waited for the lock; reconnecting again would kill a healthy one.
            if self._connection is not None and self._connection is not stale:
                return True
            ensure_reconnect_allowed(self, "reconnect")
            try:
                self.log(logging.INFO, "Attempting to reconnect...")
                await self._disconnect_locked()
                await self._connect_locked()
                self.log(logging.INFO, "Reconnection successful")
                return True
            except Exception as exc:
                self.log(logging.WARNING, f"Reconnection failed: {str(exc)}")
                return False

    async def _handle_error(self, error: Exception) -> None:
        """Delegate to the shared driver error mapping.

        The mapper recognizes the driver exception class first, then the
        MariaDB error code, then the message text, and raises the matching
        semantic error with driver diagnostics attached.
        """
        self._handle_mariadb_error(error)

    async def _handle_auto_commit(self) -> None:
        """Handle auto commit based on connection and transaction state.

        Raises:
            TransactionError: If the connection cannot commit the statement.
                The driver exception is kept as the cause. A silent WARNING
                would let a caller treat an uncommitted DML statement as
                successful.
        """
        if not self._connection:
            return

        if self._transaction_manager and self._transaction_manager.is_active:
            return

        config = self.config
        if isinstance(config, MariaDBConnectionConfig) and config.autocommit:
            return

        try:
            await self._connection.commit()
        except Exception as exc:
            raise TransactionError("Auto-commit failed") from exc

        self.log(logging.DEBUG, "Auto-committed operation")

    async def execute(
        self,
        sql: str,
        params: Optional[Tuple] = None,
        *,
        options: Optional[ExecutionOptions] = None,
        max_retries: int = 2,
        **kwargs
    ) -> QueryResult:
        """Execute a SQL statement with optional parameters asynchronously.

        Only framework ``ConnectionError`` / ``OperationalError`` instances
        whose ``transient`` flag is ``True`` are retried after a reconnect.
        Every other error, and an exhausted retry budget, is raised unchanged.
        A retry is only replayed when the caller opted in with
        ``retry_on_transient`` and no transaction is active.
        """
        if options is None:
            sql_upper = sql.strip().upper()
            if sql_upper.startswith(('SELECT', 'WITH', 'SHOW', 'DESCRIBE', 'EXPLAIN')):
                stmt_type = StatementType.DQL
            elif sql_upper.startswith(('INSERT', 'UPDATE', 'DELETE', 'REPLACE')):
                stmt_type = StatementType.DML
            else:
                stmt_type = StatementType.DDL

            column_mapping = kwargs.get('column_mapping')
            column_adapters = kwargs.get('column_adapters')

            options = ExecutionOptions(
                stmt_type=stmt_type,
                process_result_set=None,
                column_adapters=column_adapters,
                column_mapping=column_mapping
            )
        else:
            if 'column_mapping' in kwargs:
                options.column_mapping = kwargs['column_mapping']
            if 'column_adapters' in kwargs:
                options.column_adapters = kwargs['column_adapters']

        for attempt in range(max_retries + 1):
            try:
                return await super().execute(sql, params, options=options)
            except (ConnectionError, OperationalError) as exc:
                if exc.transient is not True:
                    raise
                # Replaying may duplicate a statement that already ran on the
                # server, so it needs an explicit opt-in -- and never inside a
                # transaction, where reconnecting would abandon the session's
                # uncommitted work.
                if not retry_allowed(self) or self.in_transaction:
                    raise
                if attempt >= max_retries:
                    raise

                self.log(
                    logging.WARNING,
                    f"Connection error on attempt {attempt + 1}/{max_retries + 1}: {str(exc)}"
                )
                if await self._reconnect():
                    continue

                self.log(logging.DEBUG, "Reconnection failed, aborting retry")
                raise

        raise DatabaseError(f"Execution failed after {max_retries + 1} attempts")
