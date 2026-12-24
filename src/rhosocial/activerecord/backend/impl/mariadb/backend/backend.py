# src/rhosocial/activerecord/backend/impl/mariadb/backend/backend.py
"""
MariaDB-specific synchronous implementation of the StorageBackend.

This module provides the concrete implementation for interacting with MariaDB databases,
handling connections, queries, transactions, and type adaptations tailored for MariaDB's
specific behaviors and SQL dialect.

Features:
- Connection health checking (Plan A: pre-check)
- Automatic reconnection on connection errors (Plan B: retry)
- Comprehensive error handling with MariaDB error code mapping
- Query logging support
- RETURNING clause support for INSERT, DELETE, REPLACE
"""

import logging
import threading
import time
import mariadb
from typing import Dict, List, Optional, Tuple, Union

from rhosocial.activerecord.backend.base import (
    StorageBackend,
    ensure_reconnect_allowed,
    retry_allowed,
)
from rhosocial.activerecord.backend.base.execution_logging import (
    log_batch_start,
    log_batch_summary,
    log_execution_error,
)
from rhosocial.activerecord.backend.config import ConnectionConfig, CharsetMixin
from rhosocial.activerecord.backend.errors import (
    ConnectionError,
    DatabaseError,
    OperationalError,
    TransactionError,
)
from rhosocial.activerecord.backend.options import (
    DeleteOptions,
    ExecutionOptions,
    InsertOptions,
    StatementType,
    UpdateOptions,
)
from rhosocial.activerecord.backend.result import QueryResult
from rhosocial.activerecord.backend.introspection.backend_mixin import IntrospectorBackendMixin
from rhosocial.activerecord.backend.introspection.executor import IntrospectorExecutor
from rhosocial.activerecord.backend.explain import SyncExplainBackendMixin
from rhosocial.activerecord.logging.redaction import unwrap_sensitive

from ..config import MariaDBConnectionConfig
from ..dialect import MariaDBDialect
from ..expression.introspection.status import MariaDBVersionQuery
from ..transaction import MariaDBTransactionManager
from ..mixins import (
    CONNECTION_ERROR_CODES,
    MariaDBBackendMixin,
    MariaDBConcurrencyMixin,
    driver_error_code,
)

#: The session variables the dialect answers from.
#:
#: ``SHOW SESSION VARIABLES`` returns the whole set in one round trip -- 703
#: rows on 11.8.9 -- so a variable that matters can be read without a bespoke
#: query, one this code has never heard of is still recorded, and a version's
#: own list needs no enumeration here.
_SERVER_PARAMETERS_QUERY = "SHOW SESSION VARIABLES"

#: Variables the dialect answers from that a server may scope globally only.
#: Such a variable is absent from ``SHOW SESSION VARIABLES`` and
#: ``@@SESSION.<name>`` is refused (MariaDB 10.4 answers errno 1238: "Variable
#: 'explicit_defaults_for_timestamp' is a GLOBAL variable"), while the unscoped
#: ``@@<name>`` returns the value this session runs under either way.
_UNSCOPED_PARAMETERS = ("explicit_defaults_for_timestamp",)

class MariaDBBackend(
    MariaDBBackendMixin,
    MariaDBConcurrencyMixin,
    SyncExplainBackendMixin,
    IntrospectorBackendMixin,
    StorageBackend,
):
    """Synchronous MariaDB backend implementation.

    Provides:
    - Connection health checking with automatic reconnection
    - Comprehensive error handling
    - Introspection support via the `introspector` property
    - RETURNING clause support for INSERT, DELETE, REPLACE

    Connection Error Handling:
    Plan A (Pre-check): Before each operation, check if connection is alive
    Plan B (Retry): If connection error occurs mid-query, retry up to max_retries
    """

    # Sync and async backends share one library logger name.
    _logger_name = "rhosocial.activerecord.backend.mariadb"

    def __init__(
        self,
        connection_config: Optional[Union[ConnectionConfig, MariaDBConnectionConfig]] = None,
        host: Optional[str] = None,
        port: Optional[int] = None,
        database: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        version: Optional[Tuple[int, int, int]] = None,
        **kwargs,
    ):
        """Initialize MariaDB backend.

        Args:
            connection_config: Connection configuration object.
            host: Database host (default: localhost).
            port: Database port (default: 3306).
            database: Database name (required).
            username: Database username.
            password: Database password.
            version: Expected MariaDB server version tuple.
            **kwargs: Additional connection parameters.
        """
        logging_config = kwargs.pop("logging_config", None)

        if connection_config is None:
            if database is None:
                raise ValueError("Either connection_config or database must be provided")
            connection_config = MariaDBConnectionConfig(
                host=host or "localhost",
                port=port or 3306,
                database=database,
                username=username,
                password=password,
                **kwargs,
            )

        if not isinstance(connection_config, MariaDBConnectionConfig):
            connection_config = MariaDBConnectionConfig(
                host=connection_config.host,
                port=connection_config.port,
                database=connection_config.database,
                username=connection_config.username,
                password=connection_config.password,
                charset=(
                    connection_config.charset
                    if isinstance(connection_config, CharsetMixin)
                    else "utf8mb4"
                ),
                options=connection_config.options,
            )

        super().__init__(connection_config=connection_config, logging_config=logging_config)
        self._cursor = None
        # Serialises connect/disconnect/reconnect/ping. Re-entrant because
        # connect() initialises the session through execute(), which may
        # itself probe and (in a pathological case) reconnect.
        self._connection_lock = threading.RLock()
        self._version = version or (10, 11, 0)
        self._dialect = MariaDBDialect(self._version)
        self._register_mariadb_adapters()

    def _register_mariadb_adapters(self):
        """Register MariaDB-specific type adapters."""
        from ..adapters import (
            MariaDBBitStringAdapter,
            MariaDBBlobAdapter,
            MariaDBBooleanAdapter,
            MariaDBDateAdapter,
            MariaDBDatetimeAdapter,
            MariaDBDecimalAdapter,
            MariaDBEnumAdapter,
            MariaDBGeometryAdapter,
            MariaDBIPAddressAdapter,
            MariaDBJSONAdapter,
            MariaDBMacAddressAdapter,
            MariaDBRangeAdapter,
            MariaDBSetAdapter,
            MariaDBTimeAdapter,
            MariaDBUUIDAdapter,
            MariaDBVectorAdapter,
        )

        adapters = [
            MariaDBBitStringAdapter(),
            MariaDBBlobAdapter(),
            MariaDBBooleanAdapter(),
            MariaDBDateAdapter(),
            MariaDBDatetimeAdapter(self._version),
            MariaDBDecimalAdapter(),
            MariaDBEnumAdapter(use_int_storage=False),
            # Neutral adapters are keyed by their neutral Python type, so they
            # cannot shadow the JSON/date/... adapters above.
            MariaDBGeometryAdapter(),
            MariaDBIPAddressAdapter(),
            MariaDBJSONAdapter(),
            MariaDBMacAddressAdapter(),
            MariaDBRangeAdapter(),
            MariaDBSetAdapter(),
            MariaDBTimeAdapter(),
            MariaDBUUIDAdapter(),
            MariaDBVectorAdapter(),
        ]

        for adapter in adapters:
            for py_type, db_types in adapter.supported_types.items():
                for db_type in db_types:
                    self.adapter_registry.register(adapter, py_type, db_type, allow_override=True)

        self.log(logging.DEBUG, "Registered MariaDB-specific type adapters")

    @property
    def dialect(self) -> MariaDBDialect:
        """Get the MariaDB dialect instance."""
        return self._dialect

    def connect(self) -> None:
        """Establish a connection to the MariaDB database."""
        with self._connection_lock:
            # Two threads that both saw "no connection" must not each open
            # one: the second would overwrite the first and leak it.
            if self._connection is not None:
                return
            try:
                self.log(
                    logging.INFO,
                    f"Connecting to MariaDB database: {self.config.host}:{self.config.port}/{self.config.database}"
                )

                self._connection = mariadb.connect(**self.config.get_connection_params())
                self.log(logging.INFO, "Connected to MariaDB database successfully")
                self._fetch_concurrency_hint()
                self.introspect_and_adapt()
            except mariadb.Error as e:
                self.log(logging.DEBUG, f"Failed to connect to MariaDB database: {str(e)}")
                raise ConnectionError(f"Failed to connect: {str(e)}") from e

    def disconnect(self) -> None:
        """Close the connection to the MariaDB database.

        An active transaction is rolled back first. Whatever happens to that
        rollback (it typically fails when the session already died), the
        connection object and the transaction manager are cleared in
        ``finally``: keeping a dead connection around would let the next
        statement silently run outside the caller's transaction.
        """
        with self._connection_lock:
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
                        manager.rollback()
                    except Exception as exc:  # noqa: BLE001 - the close must still run
                        self.log(
                            logging.WARNING,
                            f"Rollback during disconnect failed; the transaction outcome is "
                            f"unknown and the manager is discarded: {exc}",
                        )
                connection.close()
                self.log(logging.INFO, "Disconnected from MariaDB database")
            except mariadb.Error as e:
                self.log(logging.DEBUG, f"Error during disconnect: {str(e)}")
                raise ConnectionError(f"Failed to disconnect: {str(e)}") from e
            finally:
                self._connection = None
                self._cursor = None
                self._transaction_manager = None

    def ping(self, reconnect: bool = True) -> bool:
        """Test the database connection and optionally reconnect.

        Args:
            reconnect: If True, attempt to reconnect if the connection is dead.

        Returns:
            True if the connection is alive or was successfully reconnected.

        Raises:
            ConnectionLostError: If a reconnect is needed while a transaction
                is active. The transaction owns the connection; replacing it
                would split the caller's work across two sessions.
        """
        with self._connection_lock:
            if not self._connection:
                self.log(logging.DEBUG, "No active connection during ping")
                if not reconnect:
                    return False
                ensure_reconnect_allowed(self, "ping")
                try:
                    self.log(logging.INFO, "Reconnecting during ping")
                    self.connect()
                    return True
                except ConnectionError as e:
                    self.log(logging.WARNING, f"Reconnection failed during ping: {str(e)}")
                    return False

            try:
                self.log(logging.DEBUG, "Testing the connection with a liveness probe")
                cursor = self._connection.cursor()
                try:
                    cursor.execute(*self._liveness_probe())
                finally:
                    cursor.close()
                return True
            except mariadb.Error as e:
                self.log(logging.WARNING, f"Ping failed: {str(e)}")
                if not reconnect:
                    return False
                # Raises ConnectionLostError instead of returning False when a
                # transaction owns the connection.
                if self._reconnect():
                    return True
                self.log(logging.WARNING, "Reconnection failed after ping")
                return False

    def _get_cursor(self):
        """Get a database cursor with automatic connection health checking.

        This method implements automatic connection health checking (Plan A):
        - Checks if connection object exists
        - Attempts a simple query to verify connection is valid
        - Automatically reconnects if connection was lost -- but never while a
          transaction owns the connection (see ``ensure_reconnect_allowed``)
        """
        if not self._connection:
            self.log(logging.DEBUG, "No connection, connecting...")
            self.connect()
        else:
            try:
                cursor = self._connection.cursor()
                try:
                    cursor.execute(*self._liveness_probe())
                finally:
                    cursor.close()
            except (mariadb.Error, OSError, BrokenPipeError) as error:
                self.log(logging.DEBUG, "Connection lost, reconnecting...")
                ensure_reconnect_allowed(self, "reconnect after a lost connection")
                if not self._reconnect():
                    raise ConnectionError(
                        "Failed to reconnect to MariaDB after the connection was lost"
                    ) from error

        return self._connection.cursor()

    def _is_connection_error(self, error: Exception) -> bool:
        """Check if an error indicates a connection loss.

        Args:
            error: The exception to check.

        Returns:
            True if the error indicates a connection problem.
        """
        error_code = driver_error_code(error)
        if error_code in CONNECTION_ERROR_CODES:
            return True

        error_str = str(error).lower()
        connection_error_patterns = [
            'server has gone away',
            'lost connection',
            "can't connect",
            'connection refused',
            'broken pipe',
            'connection reset',
            'connection timed out',
        ]
        return any(pattern in error_str for pattern in connection_error_patterns)

    def _reconnect(self) -> bool:
        """Attempt to reconnect to the MariaDB server.

        Returns:
            True if reconnection was successful, False otherwise.

        Raises:
            ConnectionLostError: If a transaction owns the connection; the
                caller must roll it back or abort it first.
        """
        stale = self._connection
        with self._connection_lock:
            # Another thread may have replaced the connection while this one
            # waited for the lock; reconnecting again would kill a healthy one.
            if self._connection is not None and self._connection is not stale:
                return True
            ensure_reconnect_allowed(self, "reconnect")
            try:
                self.log(logging.INFO, "Attempting to reconnect...")
                self.disconnect()
                self.connect()
                self.log(logging.INFO, "Reconnection successful")
                return True
            except Exception as e:
                self.log(logging.WARNING, f"Reconnection failed: {str(e)}")
                return False

    def _handle_error(self, error: Exception) -> None:
        """Handle MariaDB-specific errors.

        Delegates to the shared mapper, which recognizes the driver exception
        class first, then the MariaDB error code, then the message text, and
        raises the matching semantic error with driver diagnostics attached.
        """
        self._handle_mariadb_error(error)

    def _handle_auto_commit(self) -> None:
        """Handle auto commit based on connection and transaction state.

        This hook is called by the base execute pipeline via
        _handle_auto_commit_if_needed() when not in an active transaction.

        Raises:
            TransactionError: If the connection cannot commit the statement.
                The driver exception is kept as the cause so callers still see
                why the commit failed. A silent WARNING would let a caller treat
                an uncommitted DML statement as successful.
        """
        if not self._connection:
            return

        config = self.config
        if isinstance(config, MariaDBConnectionConfig) and config.autocommit:
            return

        try:
            self._connection.commit()
        except Exception as exc:
            raise TransactionError("Auto-commit failed") from exc

        self.log(logging.DEBUG, "Auto-committed operation")

    def _prepare_sql_and_params(
        self,
        sql: str,
        params: Optional[Union[Tuple, Dict, List]]
    ) -> Tuple[str, tuple]:
        """Prepare SQL and parameters for MariaDB.

        Only performs parameter normalization. Type adapter conversions
        (datetime, dict, list, etc.) are handled centrally by the base
        ExecutionMixin.execute via prepare_parameters().

        Args:
            sql: SQL statement.
            params: Parameters for the statement.

        Returns:
            Tuple of (SQL string, parameters tuple).
        """
        if isinstance(params, dict):
            final_params = tuple(params.values()) if params else ()
        elif isinstance(params, (tuple, list)):
            final_params = tuple(params) if params else ()
        else:
            final_params = params or ()

        return sql, final_params

    def execute(
        self,
        sql: str,
        params: Optional[Union[Tuple, Dict, List]] = None,
        *,
        options: Optional[ExecutionOptions] = None,
        max_retries: int = 2,
        **kwargs
    ) -> QueryResult:
        """Execute a SQL query with automatic reconnection on connection errors.

        This method implements Plan B: Error retry mechanism for handling
        connection loss that occurs mid-query. Only framework
        ``ConnectionError`` / ``OperationalError`` instances whose ``transient``
        flag is ``True`` are retried; every other error is raised immediately.
        A retry is only replayed when the caller opted in with
        ``retry_on_transient`` (see ``retry_allowed``) and no transaction is
        active: replaying a statement whose effects may already have reached
        the server is unsafe, and a reconnect inside a transaction would split
        the caller's work across two sessions.

        Args:
            sql: The SQL statement to execute.
            params: Parameters for the statement.
            options: Execution options.
            max_retries: Maximum retry attempts for transient connection errors.
            **kwargs: Additional arguments.

        Returns:
            QueryResult for the completed statement.

        Raises:
            DatabaseError: Always raised on failure. The framework error mapped
                by ``_handle_error`` is raised unchanged; a retry that exhausts
                its budget re-raises the original framework error instead of
                translating it a second time.
        """
        if options is None:
            sql_upper = sql.strip().upper()
            if sql_upper.startswith(('SELECT', 'WITH', 'SHOW', 'DESCRIBE', 'PRAGMA', 'EXPLAIN')):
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
                return super().execute(sql, params, options=options)
            except (ConnectionError, OperationalError) as exc:
                # The shared mapper already translated the driver error and
                # marked genuine infrastructure failures transient. Anything
                # else (authentication, non-transient shutdowns, integrity or
                # query errors) must not be retried.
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
                if self._reconnect():
                    continue

                self.log(logging.DEBUG, "Reconnection failed, aborting retry")
                raise

        raise DatabaseError(f"Execution failed after {max_retries + 1} attempts")

    def execute_many(
        self,
        sql: str,
        params_list: List[Tuple],
        *,
        options: Optional[ExecutionOptions] = None,
    ) -> QueryResult:
        """Execute batch operations with the same SQL statement and multiple parameter sets.

        The batch goes through the same error mapper as ``execute``, so a
        deadlock stays a ``DeadlockError`` and a lock wait stays a
        ``LockError``. Auto-commit runs before the result is returned; a
        commit failure propagates as ``TransactionError``.

        Args:
            sql: The SQL statement to execute.
            params_list: List of parameter tuples.
            options: Optional ExecutionOptions carrying the logging context.

        Returns:
            QueryResult containing the total affected rows.

        Raises:
            DatabaseError: The mapped semantic error from ``_handle_error``.
                Never returns ``None`` on failure.
        """
        if options is None:
            options = ExecutionOptions(stmt_type=StatementType.DML)
        params_list = [unwrap_sensitive(params) for params in params_list]
        log_batch_start(self, sql, params_list, options)
        start_time = time.perf_counter()

        try:
            if not self._connection:
                self.log(logging.DEBUG, "No active connection, establishing new connection")
                self.connect()

            cursor = self._cursor or self._get_cursor()
            cursor.executemany(sql, params_list)
            rowcount = cursor.rowcount
            duration = time.perf_counter() - start_time

            log_batch_summary(self, sql, params_list, rowcount, duration, options)
            # Batch DML is only successful once it is committed: the caller
            # must not receive a result for a batch that is still uncommitted.
            self._handle_auto_commit_if_needed()
            return QueryResult(affected_rows=rowcount, duration=duration)
        except Exception as e:
            log_execution_error(self, e, options)
            # Framework errors (including the TransactionError raised by
            # _handle_auto_commit) are already in the taxonomy and keep their
            # type; only raw driver failures go through the shared mapper.
            if isinstance(e, DatabaseError):
                raise
            self._handle_error(e)
            raise DatabaseError(str(e)) from e

    def executescript(self, sql_script: str) -> None:
        """Execute a multi-statement SQL script.

        MariaDB supports multiple statements in a single execute() call.
        This method executes the entire script without splitting, which
        properly handles BEGIN...END blocks in triggers, procedures, and functions.

        Args:
            sql_script: SQL script with multiple statements separated by semicolons.
        """
        self.log(logging.DEBUG, "Executing SQL script")
        start_time = time.perf_counter()

        try:
            if not self._connection:
                self.log(logging.DEBUG, "No active connection, establishing new connection")
                self.connect()

            cursor = self._cursor or self._get_cursor()

            # MariaDB supports multi-statement execution directly
            # Execute the entire script - this handles BEGIN...END blocks correctly
            cursor.execute(sql_script)

            # Consume all result sets (for multi-statement queries)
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

    @property
    def transaction_manager(self) -> MariaDBTransactionManager:
        """Get the transaction manager."""
        if not self._transaction_manager:
            if not self._connection:
                self.log(logging.DEBUG, "Initializing connection for transaction manager")
                self.connect()
            self.log(logging.DEBUG, "Creating new transaction manager")
            self._transaction_manager = MariaDBTransactionManager(self, self.logger)
        return self._transaction_manager

    def get_server_version(self) -> Tuple[int, int, int]:
        """Get MariaDB server version.

        Returns:
            Tuple of (major, minor, patch) version numbers.
        """
        if self._server_version_cache is not None:
            return self._server_version_cache

        try:
            if not self._connection:
                self.connect()
            cursor = self._connection.cursor()
            cursor.execute(*MariaDBVersionQuery(self.dialect).to_sql())
            version_str = cursor.fetchone()[0]
            cursor.close()

            parts = version_str.split("-")[0].split(".")
            major = int(parts[0])
            minor = int(parts[1]) if len(parts) > 1 else 0
            patch = int(parts[2]) if len(parts) > 2 else 0

            self._server_version_cache = (major, minor, patch)
            self.log(logging.INFO, f"Detected MariaDB version: {major}.{minor}.{patch}")
            return self._server_version_cache
        except Exception as e:
            error_msg = f"Failed to determine MariaDB version: {str(e)}"
            self.log(logging.DEBUG, error_msg)
            raise OperationalError(error_msg) from e

    def introspect_and_adapt(self) -> None:
        """Introspect backend and adapt to actual server capabilities."""
        if not self._connection:
            self.connect()

        version = self.get_server_version()
        self._version = version
        self._dialect = MariaDBDialect(version)
        self._register_mariadb_adapters()
        self.log(logging.INFO, f"Adapted dialect version to MariaDB {version[0]}.{version[1]}.{version[2]}")
        self._record_server_parameters()

    def _record_server_parameters(self) -> None:
        """Record the session variables the dialect answers from.

        These belong to the session, not to the version: an operator may have
        changed them. Read once here, now that a connection exists, so asking
        the dialect gets the server's real answer. A server that cannot report
        them leaves them unrecorded, and the log line says so rather than a
        guessed value being stored.

        A variable the server scopes globally only is missing from the bulk
        listing, so it is read without a scope (see
        ``_UNSCOPED_PARAMETERS``) instead of being left to a default.
        """
        if self._dialect is None:
            return
        try:
            rows = self.execute(_SERVER_PARAMETERS_QUERY, ()).data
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
                value = self.execute(f"SELECT @@{name} AS value", ()).data[0]["value"]
            except Exception as error:  # noqa: BLE001 - reported, left unrecorded
                self.log(
                    logging.WARNING,
                    f"could not read @@{name} on this server: {error}",
                )
                continue
            recorded[name] = str(value)
        self._dialect.set_server_parameters(recorded)

    def _create_introspector(self):
        """Create the MariaDB introspector instance."""
        from ..introspection import MariaDBIntrospector
        return MariaDBIntrospector(self, IntrospectorExecutor(self))

    def insert(self, options: InsertOptions) -> QueryResult:
        """Insert a record with special handling for RETURNING clause."""
        result = super().insert(options)
        if (
            result.affected_rows == 0
            and options.returning_columns is not None
            and options.returning_columns
            and result.data is not None
            and len(result.data) > 0
        ):
            result.affected_rows = len(result.data)
        return result

    def update(self, options: UpdateOptions) -> QueryResult:
        """Update records with special handling for RETURNING clause."""
        result = super().update(options)
        if (
            result.affected_rows == 0
            and options.returning_columns is not None
            and options.returning_columns
            and result.data is not None
            and len(result.data) > 0
        ):
            result.affected_rows = len(result.data)
        return result

    def delete(self, options: DeleteOptions) -> QueryResult:
        """Delete records with special handling for RETURNING clause."""
        result = super().delete(options)
        if (
            result.affected_rows == 0
            and options.returning_columns is not None
            and options.returning_columns
            and result.data is not None
            and len(result.data) > 0
        ):
            result.affected_rows = len(result.data)
        return result

    def _parse_explain_result(self, raw_rows, sql, duration):
        """Parse EXPLAIN result into MariaDB's typed result.

        The plan's shape comes from the rows themselves rather than being
        assumed tabular: a single ``EXPLAIN``/``ANALYZE`` text cell is kept
        raw and reported through ``plan_format`` (see
        :meth:`MariaDBExplainResult.from_raw_rows`).
        """
        from ..explain import MariaDBExplainResult

        return MariaDBExplainResult.from_raw_rows(raw_rows, sql, duration)
