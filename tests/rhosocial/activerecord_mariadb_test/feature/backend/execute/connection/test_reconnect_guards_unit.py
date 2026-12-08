# tests/rhosocial/activerecord_mariadb_test/feature/backend/execute/connection/test_reconnect_guards_unit.py
"""Database-free tests for the MariaDB reconnect and retry guards.

The core helpers under test:

- ``ensure_reconnect_allowed`` refuses to replace a connection that an active
  transaction owns (``ConnectionLostError``);
- ``retry_allowed`` is the explicit ``retry_on_transient`` opt-in.

The fakes below model a session that died: every cursor operation raises a
driver error, and ``close()`` is recorded so a test can prove the old
connection was not torn down. No MariaDB server is needed.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

mariadb = pytest.importorskip("mariadb")

from rhosocial.activerecord.backend.base.execution import (  # noqa: E402
    AsyncExecutionMixin,
    ExecutionMixin,
)
from rhosocial.activerecord.backend.errors import (  # noqa: E402
    ConnectionLostError,
    OperationalError,
    attach_diagnostics,
)
from rhosocial.activerecord.backend.impl.mariadb.backend import (  # noqa: E402
    AsyncMariaDBBackend,
    MariaDBBackend,
)
from rhosocial.activerecord.backend.result import QueryResult  # noqa: E402


def _make_backend(**overrides) -> MariaDBBackend:
    """Build a sync backend without opening a connection."""
    return MariaDBBackend(database="reconnect_guard_db", **overrides)


def _make_async_backend(**overrides) -> AsyncMariaDBBackend:
    """Build an async backend without opening a connection.

    ``options`` is applied to the config after construction: the async
    constructor only forwards driver-level kwargs.
    """
    options = overrides.pop("options", None)
    backend = AsyncMariaDBBackend(database="reconnect_guard_db", **overrides)
    if options:
        backend.config.options.update(options)
    return backend


def _transient_error() -> OperationalError:
    """A lost connection, as the shared mapper reports it."""
    return attach_diagnostics(
        OperationalError("Lost connection to server during query"),
        operation="execute",
        driver_code=2013,
        backend="mariadb",
        transient=True,
    )


class _DeadCursor:
    """Sync cursor whose every statement fails like a dead session."""

    def __init__(self, error: Exception):
        self.error = error
        self.closed = False

    def execute(self, *args):
        raise self.error

    def close(self):
        self.closed = True


class _DeadConnection:
    """Sync connection that is no longer usable."""

    def __init__(self, error: Exception = None):
        self.error = error or mariadb.Error(
            "Lost connection to MariaDB server during query", 2013
        )
        self.closed = False

    def cursor(self):
        return _DeadCursor(self.error)

    def close(self):
        self.closed = True


class _AsyncDeadCursor(_DeadCursor):
    async def execute(self, *args):
        raise self.error

    async def close(self):
        self.closed = True


class _AsyncDeadConnection(_DeadConnection):
    def cursor(self):
        return _AsyncDeadCursor(self.error)

    async def close(self):
        self.closed = True


class _LiveCursor:
    def __init__(self):
        self.closed = False

    def execute(self, *args):
        pass

    def close(self):
        self.closed = True


class _AsyncLiveCursor(_LiveCursor):
    async def execute(self, *args):
        pass

    async def close(self):
        self.closed = True


class _LiveConnection:
    def __init__(self):
        self.closed = False

    def cursor(self):
        return _LiveCursor()

    def close(self):
        self.closed = True


class _AsyncLiveConnection(_LiveConnection):
    def cursor(self):
        return _AsyncLiveCursor()

    async def close(self):
        self.closed = True


class _Manager:
    """Transaction manager double with an explicit active flag."""

    def __init__(self, is_active: bool = False, rollback_error: Exception = None):
        self.is_active = is_active
        self.rollback_error = rollback_error
        self.rollback_calls = 0

    def rollback(self):
        self.rollback_calls += 1
        if self.rollback_error is not None:
            raise self.rollback_error


class _AsyncManager(_Manager):
    async def rollback(self):
        self.rollback_calls += 1
        if self.rollback_error is not None:
            raise self.rollback_error


class TestCursorReconnectGuard:
    """The pre-ping must never replace a transaction's connection."""

    def test_get_cursor_refuses_reconnect_inside_transaction(self):
        backend = _make_backend()
        connection = _DeadConnection()
        backend._connection = connection
        backend._transaction_manager = _Manager(is_active=True)

        with pytest.raises(ConnectionLostError):
            backend._get_cursor()

        # The dead connection is still installed: replacing it would split
        # the caller's transaction across two sessions.
        assert backend._connection is connection
        assert connection.closed is False

    def test_ping_refuses_reconnect_inside_transaction(self):
        backend = _make_backend()
        connection = _DeadConnection()
        backend._connection = connection
        backend._transaction_manager = _Manager(is_active=True)

        with pytest.raises(ConnectionLostError):
            backend.ping(reconnect=True)

        assert backend._connection is connection
        assert connection.closed is False

    def test_get_cursor_reconnects_when_idle(self):
        backend = _make_backend()
        backend._connection = _DeadConnection()
        live = _LiveConnection()

        def fake_reconnect():
            backend._connection = live
            return True

        backend._reconnect = fake_reconnect

        cursor = backend._get_cursor()

        assert isinstance(cursor, _LiveCursor)
        assert backend._connection is live


class TestAsyncCursorReconnectGuard:
    """Async counterpart of the pre-ping guard."""

    @pytest.mark.asyncio
    async def test_get_cursor_refuses_reconnect_inside_transaction(self):
        backend = _make_async_backend()
        connection = _AsyncDeadConnection()
        backend._connection = connection
        backend._transaction_manager = _AsyncManager(is_active=True)

        with pytest.raises(ConnectionLostError):
            await backend._get_cursor()

        assert backend._connection is connection
        assert connection.closed is False

    @pytest.mark.asyncio
    async def test_ping_refuses_reconnect_inside_transaction(self):
        backend = _make_async_backend()
        connection = _AsyncDeadConnection()
        backend._connection = connection
        backend._transaction_manager = _AsyncManager(is_active=True)

        with pytest.raises(ConnectionLostError):
            await backend.ping(reconnect=True)

        assert backend._connection is connection
        assert connection.closed is False

    @pytest.mark.asyncio
    async def test_get_cursor_reconnects_when_idle(self):
        backend = _make_async_backend()
        backend._connection = _AsyncDeadConnection()
        live = _AsyncLiveConnection()

        async def fake_reconnect():
            backend._connection = live
            return True

        backend._reconnect = fake_reconnect

        cursor = await backend._get_cursor()

        assert isinstance(cursor, _AsyncLiveCursor)
        assert backend._connection is live


class TestExecuteRetryPolicy:
    """Replaying a statement requires an explicit opt-in."""

    def test_no_retry_by_default(self, monkeypatch):
        backend = _make_backend()
        backend._reconnect = MagicMock(return_value=True)
        error = _transient_error()
        attempts = []

        def fake_execute(self, sql, params=None, *, options=None):
            attempts.append(sql)
            raise error

        monkeypatch.setattr(ExecutionMixin, "execute", fake_execute)

        with pytest.raises(OperationalError) as exc_info:
            backend.execute("INSERT INTO t VALUES (1)", max_retries=2)

        assert exc_info.value is error
        assert len(attempts) == 1
        backend._reconnect.assert_not_called()

    def test_retry_with_the_opt_in(self, monkeypatch):
        backend = _make_backend(options={"retry_on_transient": True})
        backend._reconnect = MagicMock(return_value=True)
        attempts = []

        def fake_execute(self, sql, params=None, *, options=None):
            attempts.append(sql)
            if len(attempts) == 1:
                raise _transient_error()
            return QueryResult(affected_rows=1, duration=0.0)

        monkeypatch.setattr(ExecutionMixin, "execute", fake_execute)

        result = backend.execute("INSERT INTO t VALUES (1)", max_retries=1)

        assert result.affected_rows == 1
        assert len(attempts) == 2
        backend._reconnect.assert_called_once()

    def test_no_retry_inside_a_transaction_even_with_the_opt_in(self, monkeypatch):
        backend = _make_backend(options={"retry_on_transient": True})
        backend._transaction_manager = _Manager(is_active=True)
        backend._reconnect = MagicMock(return_value=True)
        error = _transient_error()
        attempts = []

        def fake_execute(self, sql, params=None, *, options=None):
            attempts.append(sql)
            raise error

        monkeypatch.setattr(ExecutionMixin, "execute", fake_execute)

        with pytest.raises(OperationalError) as exc_info:
            backend.execute("INSERT INTO t VALUES (1)", max_retries=2)

        assert exc_info.value is error
        assert len(attempts) == 1
        backend._reconnect.assert_not_called()


class TestAsyncExecuteRetryPolicy:
    """Async counterpart of the retry policy."""

    @pytest.mark.asyncio
    async def test_no_retry_by_default(self, monkeypatch):
        backend = _make_async_backend()
        backend._reconnect = AsyncMock(return_value=True)
        error = _transient_error()
        attempts = []

        async def fake_execute(self, sql, params=None, *, options=None):
            attempts.append(sql)
            raise error

        monkeypatch.setattr(AsyncExecutionMixin, "execute", fake_execute)

        with pytest.raises(OperationalError) as exc_info:
            await backend.execute("INSERT INTO t VALUES (1)", max_retries=2)

        assert exc_info.value is error
        assert len(attempts) == 1
        backend._reconnect.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_retry_with_the_opt_in(self, monkeypatch):
        backend = _make_async_backend(options={"retry_on_transient": True})
        backend._reconnect = AsyncMock(return_value=True)
        attempts = []

        async def fake_execute(self, sql, params=None, *, options=None):
            attempts.append(sql)
            if len(attempts) == 1:
                raise _transient_error()
            return QueryResult(affected_rows=1, duration=0.0)

        monkeypatch.setattr(AsyncExecutionMixin, "execute", fake_execute)

        result = await backend.execute("INSERT INTO t VALUES (1)", max_retries=1)

        assert result.affected_rows == 1
        assert len(attempts) == 2
        backend._reconnect.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_retry_inside_a_transaction_even_with_the_opt_in(self, monkeypatch):
        backend = _make_async_backend(options={"retry_on_transient": True})
        backend._transaction_manager = _AsyncManager(is_active=True)
        backend._reconnect = AsyncMock(return_value=True)
        error = _transient_error()
        attempts = []

        async def fake_execute(self, sql, params=None, *, options=None):
            attempts.append(sql)
            raise error

        monkeypatch.setattr(AsyncExecutionMixin, "execute", fake_execute)

        with pytest.raises(OperationalError) as exc_info:
            await backend.execute("INSERT INTO t VALUES (1)", max_retries=2)

        assert exc_info.value is error
        assert len(attempts) == 1
        backend._reconnect.assert_not_awaited()


class TestDisconnectClearsState:
    """A failed rollback must not leave the dead connection installed."""

    def test_disconnect_clears_connection_after_rollback_failure(self):
        backend = _make_backend()
        connection = _DeadConnection()
        manager = _Manager(is_active=True, rollback_error=RuntimeError("session is gone"))
        backend._connection = connection
        backend._transaction_manager = manager

        backend.disconnect()

        assert manager.rollback_calls == 1
        assert connection.closed is True
        assert backend._connection is None
        assert backend._transaction_manager is None


class TestAsyncDisconnectClearsState:
    """Async counterpart of the disconnect contract."""

    @pytest.mark.asyncio
    async def test_disconnect_clears_connection_after_rollback_failure(self):
        backend = _make_async_backend()
        connection = _AsyncDeadConnection()
        manager = _AsyncManager(is_active=True, rollback_error=RuntimeError("session is gone"))
        backend._connection = connection
        backend._transaction_manager = manager

        await backend.disconnect()

        assert manager.rollback_calls == 1
        assert connection.closed is True
        assert backend._connection is None
        assert backend._transaction_manager is None


class TestErrorClassification:
    """The connector's wording for a lost session must stay recoverable."""

    def test_connection_lost_during_read_is_transient(self):
        backend = _make_backend()
        driver_error = mariadb.Error("Connection lost during read", 0)

        with pytest.raises(OperationalError) as exc_info:
            backend._handle_mariadb_error(driver_error)

        assert exc_info.value.transient is True
