# tests/rhosocial/activerecord_mariadb_test/feature/backend/execute/dml_update_delete/test_lock_failure_mapping.py
"""A lock conflict is a ``LockError``, never a missing row.

MariaDB reports both ``FOR UPDATE NOWAIT`` and a lock-wait timeout as errno
1205. The two situations are different at the SQL level but identical at the
driver level, so the mapper must not branch on the code to tell them apart:
both have to land on ``LockError`` with ``driver_code == 1205`` and
``transient is True``.

The last test drives the same fact through ActiveRecord's delete path. A
follow-up pre-read (``FOLLOW_UP`` / ``BEFORE_WRITE`` / ``ROW`` lock) is forced
even on a server that supports ``DELETE ... RETURNING``, so the row lock, not
the DELETE itself, produces the error. A lock failure must propagate as a
``LockError`` and must not be mistaken for a deleted row (affected rows zero
or an absent snapshot).
"""

from typing import ClassVar

import pytest
from rhosocial.activerecord.backend.errors import (
    DeadlockError,
    LockError,
    RecordNotFound,
)
from rhosocial.activerecord.backend.suggestion import (
    DMLReturningSuggestion,
    FollowUpKeySource,
    FollowUpLock,
    FollowUpReadPlan,
    FollowUpTiming,
    ReturningColumns,
    ReturningConsistency,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    ReturningValueType,
)
from rhosocial.activerecord.base import FieldProxy
from rhosocial.activerecord.field import IntegerPKMixin
from rhosocial.activerecord.model import ActiveRecord

pytestmark = [pytest.mark.feature]

#: MariaDB's own code for "Lock wait timeout exceeded".
LOCK_WAIT_TIMEOUT_CODE = 1205


class LockDeleteRecord(IntegerPKMixin, ActiveRecord):
    """A row whose delete keeps a full pre-write snapshot."""

    @classmethod
    def table_name(cls) -> str:
        return "t_lock_delete_row"

    c: ClassVar[FieldProxy] = FieldProxy()

    name: str
    value: int = 0


def _assert_lock_error(error: Exception) -> None:
    """Assert the one classification both 1205 situations must share."""
    assert isinstance(error, LockError), error
    assert not isinstance(error, DeadlockError), error
    assert not isinstance(error, RecordNotFound), error
    assert error.driver_code == LOCK_WAIT_TIMEOUT_CODE, error
    assert error.transient is True, error
    assert error.retryable is True, error


def _rollback(backend) -> None:
    """Release whatever transaction state the connection may still hold."""
    if backend.in_transaction:
        try:
            backend.rollback_transaction()
        except Exception:
            pass
    try:
        connection = backend._connection
        if connection is not None:
            connection.rollback()
    except Exception:
        pass


def _create_locked_table(backend, table: str) -> None:
    backend.execute(f"DROP TABLE IF EXISTS `{table}`")
    backend.execute(
        f"CREATE TABLE `{table}` ("
        "`id` INT PRIMARY KEY, "
        "`name` VARCHAR(191) NOT NULL"
        ") ENGINE=InnoDB"
    )
    backend.execute(f"INSERT INTO `{table}` (`id`, `name`) VALUES (1, 'held')")


def _require_row_locks(backend) -> None:
    """Skip a server that cannot take a row lock at all."""
    if not backend.dialect.supports_for_update():
        pytest.skip(
            "MariaDB {} has no FOR UPDATE row locks".format(
                ".".join(str(part) for part in backend.dialect.version)
            )
        )


def _require_returning_delete_gate(backend) -> None:
    """Skip below the gate where the forced plan is the natural one.

    The delete test deliberately overrides the dialect to a follow-up read on
    a server whose real plan would be ``DELETE ... RETURNING``. That override
    is what makes the locked pre-read the failing step. Below 10.2 the server
    has no ``RETURNING`` clause to override, so the gate names the boundary
    instead of hardcoding a server version.
    """
    if not backend.dialect.supports_returning_delete():
        pytest.skip(
            "MariaDB {} has no DELETE ... RETURNING (requires 10.2+); the "
            "forced follow-up plan cannot be distinguished from the natural "
            "plan below that gate".format(".".join(str(part) for part in backend.dialect.version))
        )


@pytest.mark.parametrize(
    "table, statement",
    [
        ("t_lock_nowait", "SELECT `id` FROM `{table}` WHERE `id` = %s FOR UPDATE NOWAIT"),
        ("t_lock_wait", "SELECT `id` FROM `{table}` WHERE `id` = %s FOR UPDATE"),
    ],
)
def test_a_same_row_conflict_maps_to_lock_error(
    mariadb_backend, mariadb_control_backend, table, statement
):
    """NOWAIT and a timed-out wait are the same classified error.

    The holder keeps an exclusive row lock in an open transaction. The other
    connection asks for the same row. MariaDB answers both requests with errno
    1205, so the framework must answer both with ``LockError`` and its
    diagnostics, regardless of which spelling triggered the wait.
    """
    backend = mariadb_backend
    holder = mariadb_control_backend
    _require_row_locks(backend)

    if "NOWAIT" in statement and not backend.dialect.supports_for_update_nowait():
        pytest.skip(
            "MariaDB {} has no FOR UPDATE NOWAIT (it arrived in 10.3)".format(
                ".".join(str(part) for part in backend.dialect.version)
            )
        )

    _create_locked_table(backend, table)
    holder.begin_transaction()
    # Put the waiter in a transaction too: an explicit transaction keeps the
    # locking read in lock-wait mode whatever the session's autocommit setting.
    backend.begin_transaction()
    try:
        holder.execute(f"SELECT `id` FROM `{table}` WHERE `id` = %s FOR UPDATE", (1,))
        backend.execute("SET SESSION innodb_lock_wait_timeout = 1")

        with pytest.raises(LockError) as info:
            backend.execute(statement.format(table=table), (1,))

        _assert_lock_error(info.value)
        assert backend.fetch_one(f"SELECT COUNT(*) AS c FROM `{table}`")["c"] == 1
    finally:
        _rollback(holder)
        _rollback(backend)
        try:
            backend.execute(f"DROP TABLE IF EXISTS `{table}`")
        except Exception:
            pass


def test_a_held_row_makes_a_delete_report_a_lock_error(
    mariadb_backend, mariadb_control_backend, monkeypatch
):
    """A locked pre-read refuses the delete; it does not report zero rows.

    The dialect class is stubbed so the delete must use a follow-up read that
    takes a row lock, even when the real server could return the deleted row
    directly (``DELETE ... RETURNING`` from 10.2). The holder owns the row, so
    the pre-read hits errno 1205. The error has to escape as ``LockError``;
    returning ``0`` or leaving a snapshot would read as "the row was already
    gone", which is the wrong answer.
    """
    backend = mariadb_backend
    holder = mariadb_control_backend
    _require_row_locks(backend)
    _require_returning_delete_gate(backend)

    plan = DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.FOLLOW_UP,
        result=ReturningResult.ROW,
        columns=ReturningColumns.ANY,
        value_type=ReturningValueType.ANY,
        scope=ReturningScope.SINGLE,
        consistency=ReturningConsistency.SAME_TRANSACTION,
        follow_up=FollowUpReadPlan(
            timing=FollowUpTiming.BEFORE_WRITE,
            key_source=FollowUpKeySource.PRIMARY_KEY,
            columns=ReturningColumns.ANY,
            scope=ReturningScope.SINGLE,
            consistency=ReturningConsistency.SAME_TRANSACTION,
            lock=FollowUpLock.ROW,
        ),
    )
    LockDeleteRecord.__backend__ = backend
    LockDeleteRecord.__connection_config__ = backend.config
    backend.execute("DROP TABLE IF EXISTS `t_lock_delete_row`")
    backend.execute(
        "CREATE TABLE `t_lock_delete_row` ("
        "`id` INT AUTO_INCREMENT PRIMARY KEY, "
        "`name` VARCHAR(191) NOT NULL, "
        "`value` INT NOT NULL DEFAULT 0"
        ") ENGINE=InnoDB"
    )

    # Create the row before stubbing the dialect: the plan below is a DELETE
    # plan, and an INSERT reading it would look for a row that cannot exist yet.
    record = LockDeleteRecord(name="held", value=7)
    record.save()
    row_id = record.id
    monkeypatch.setattr(type(backend.dialect), "suggest_dml_returning", lambda self, request: plan)

    pre_reads = []
    original = type(record)._read_snapshot_row

    def spy(self, *, lock=False):
        pre_reads.append(lock)
        return original(self, lock=lock)

    monkeypatch.setattr(type(record), "_read_snapshot_row", spy)

    holder.begin_transaction()
    try:
        holder.execute(
            "SELECT `id` FROM `t_lock_delete_row` WHERE `id` = %s FOR UPDATE",
            (row_id,),
        )
        backend.execute("SET SESSION innodb_lock_wait_timeout = 1")

        with pytest.raises(LockError) as info:
            record.delete(keep_snapshot=True)

        _assert_lock_error(info.value)
        assert pre_reads == [True], "the delete did not take the locked pre-read"
        assert record.deleted_snapshot is None
        assert record.id == row_id
        assert backend.fetch_one("SELECT COUNT(*) AS c FROM `t_lock_delete_row`")["c"] == 1
    finally:
        _rollback(holder)
        _rollback(backend)
        try:
            backend.execute("DROP TABLE IF EXISTS `t_lock_delete_row`")
        except Exception:
            pass
        LockDeleteRecord.__backend__ = None
        LockDeleteRecord.__connection_config__ = None
