# tests/rhosocial/activerecord_mariadb_test/feature/backend/execute/dml_update_delete/test_update_all_json_adapter.py
"""``update_all`` routes values through the model's field adapters on MariaDB.

A ``JSON`` list column must survive a bulk update exactly as it survives
``save()``: an empty Python list is serialised by the JSON adapter selected from
the field declaration instead of being handed to the driver as a Python
container, and reading the row back yields a Python list. MariaDB's ``JSON`` is
a ``LONGTEXT`` alias with a ``json_valid`` check, so the column accepts only a
document -- the container is rejected, not coerced.
"""

from typing import ClassVar, List, Optional

import pytest
import pytest_asyncio
from typing_extensions import Annotated

from rhosocial.activerecord.backend.expression.types import JsonType
from rhosocial.activerecord.backend.impl.mariadb.backend import (
    AsyncMariaDBBackend,
    MariaDBBackend,
)
from rhosocial.activerecord.base import FieldProxy, UseColumn, UseSqlType
from rhosocial.activerecord.model import ActiveRecord, AsyncActiveRecord

_TABLE = "json_list_records"
_CREATE_TABLE = (
    f"CREATE TABLE {_TABLE} ("
    "id INT AUTO_INCREMENT PRIMARY KEY, "
    "name VARCHAR(64) NOT NULL, "
    "artifacts JSON NOT NULL, "
    "payload JSON NOT NULL, "
    "items_json JSON NOT NULL"
    ") ENGINE=InnoDB"
)


class JsonListRecord(ActiveRecord):
    __primary_key__ = "id"

    @classmethod
    def table_name(cls) -> str:
        return _TABLE

    c: ClassVar[FieldProxy] = FieldProxy()

    id: Optional[int] = None
    name: str = ""
    artifacts: Annotated[List[dict], UseSqlType(JsonType())] = []
    payload: Annotated[List[dict], UseSqlType(JsonType())] = []
    items: Annotated[List[dict], UseColumn("items_json"), UseSqlType(JsonType())] = []


class AsyncJsonListRecord(AsyncActiveRecord):
    __primary_key__ = "id"

    @classmethod
    def table_name(cls) -> str:
        return _TABLE

    c: ClassVar[FieldProxy] = FieldProxy()

    id: Optional[int] = None
    name: str = ""
    artifacts: Annotated[List[dict], UseSqlType(JsonType())] = []
    payload: Annotated[List[dict], UseSqlType(JsonType())] = []
    items: Annotated[List[dict], UseColumn("items_json"), UseSqlType(JsonType())] = []


def _require_json_column(dialect) -> None:
    """The JSON alias arrived in MariaDB 10.2.7."""
    if not dialect.supports_json_type():
        pytest.skip("MariaDB below 10.2.7 has no JSON column type")


@pytest.fixture
def json_list_model(mariadb_backend_single):
    _require_json_column(mariadb_backend_single.dialect)
    backend = mariadb_backend_single
    backend.execute(f"DROP TABLE IF EXISTS {_TABLE}")
    backend.execute(_CREATE_TABLE)
    JsonListRecord.configure(backend.config, MariaDBBackend)
    try:
        yield JsonListRecord
    finally:
        backend.execute(f"DROP TABLE IF EXISTS {_TABLE}")
        JsonListRecord.backend().disconnect()


@pytest_asyncio.fixture
async def async_json_list_model(async_mariadb_backend_single):
    _require_json_column(async_mariadb_backend_single.dialect)
    backend = async_mariadb_backend_single
    await backend.execute(f"DROP TABLE IF EXISTS {_TABLE}")
    await backend.execute(_CREATE_TABLE)
    await AsyncJsonListRecord.configure(backend.config, AsyncMariaDBBackend)
    try:
        yield AsyncJsonListRecord
    finally:
        await backend.execute(f"DROP TABLE IF EXISTS {_TABLE}")
        await AsyncJsonListRecord.backend().disconnect()


class TestUpdateAllAdaptsJsonListColumn:
    def test_empty_list_is_written_and_read_back_as_list(self, json_list_model):
        record = json_list_model(
            name="run-1",
            artifacts=[{"name": "sheet"}],
            payload=[{"name": "note"}],
            items=[{"name": "initial"}],
        )
        record.save()

        affected = (
            json_list_model.query()
            .where(json_list_model.c.name == "run-1")
            .update_all({"artifacts": [], "payload": []})
        )

        assert affected == 1
        loaded = json_list_model.query().where(json_list_model.c.name == "run-1").one()
        assert loaded.artifacts == []
        assert loaded.payload == []
        assert loaded.items == [{"name": "initial"}]

    def test_non_empty_list_replaces_the_previous_value(self, json_list_model):
        record = json_list_model(name="run-2", artifacts=[], payload=[], items=[])
        record.save()

        json_list_model.query().where(json_list_model.c.name == "run-2").update_all(
            {
                "artifacts": [{"name": "sheet"}, {"name": "chart"}],
                "payload": [{"name": "json-column"}],
                "items": [{"name": "custom-column"}],
            }
        )

        loaded = json_list_model.query().where(json_list_model.c.name == "run-2").one()
        assert loaded.artifacts == [{"name": "sheet"}, {"name": "chart"}]
        assert loaded.payload == [{"name": "json-column"}]
        assert loaded.items == [{"name": "custom-column"}]


class TestAsyncUpdateAllAdaptsJsonListColumn:
    async def test_empty_list_is_written_and_read_back_as_list(self, async_json_list_model):
        record = async_json_list_model(
            name="run-async",
            artifacts=[{"name": "sheet"}],
            payload=[{"name": "note"}],
            items=[{"name": "initial"}],
        )
        await record.save()

        affected = (
            await async_json_list_model.query()
            .where(async_json_list_model.c.name == "run-async")
            .update_all({"artifacts": [], "payload": []})
        )

        assert affected == 1
        loaded = (
            await async_json_list_model.query()
            .where(async_json_list_model.c.name == "run-async")
            .one()
        )
        assert loaded.artifacts == []
        assert loaded.payload == []
        assert loaded.items == [{"name": "initial"}]

    async def test_non_empty_list_replaces_the_previous_value(self, async_json_list_model):
        record = async_json_list_model(name="run-async-2", artifacts=[], payload=[], items=[])
        await record.save()

        await async_json_list_model.query().where(
            async_json_list_model.c.name == "run-async-2"
        ).update_all(
            {
                "artifacts": [{"name": "sheet"}],
                "payload": [{"name": "json-column"}],
                "items": [{"name": "custom-column"}],
            }
        )

        loaded = (
            await async_json_list_model.query()
            .where(async_json_list_model.c.name == "run-async-2")
            .one()
        )
        assert loaded.artifacts == [{"name": "sheet"}]
        assert loaded.payload == [{"name": "json-column"}]
        assert loaded.items == [{"name": "custom-column"}]
