# src/rhosocial/activerecord/backend/impl/mariadb/suggestion/data_type_suggestions.py
"""MariaDB's **suggested data types**: what a bare field is declared as here.

The DDL half of the type answer; :mod:`.column_type` is the operation half.

Shapes this server forces:

* **a document and the four sequence entries share ``JSON``**: MariaDB has no
  array type, and its ``JSON`` column already holds an array.
* **a UUID is native from 10.7 on.** Before that the server has no ``UUID``
  type, so the suggestion falls back to ``VARCHAR(36)``; the table is
  therefore assembled per instance rather than being one module constant, and
  a dialect whose version is not known yet answers with the native form.
* **a bit string is text here.** The adapter writes the value as its digits
  (or bytes), and ``BIT(n)`` would need a width the annotation does not carry.
* **a vector is text here.** MariaDB 11.7's ``VECTOR`` needs a dimension, and
  the adapter's text form round-trips through a text column.

The three parameter-carrying families (``Vector``, ``Range``, ``Multirange``)
name text carriers, and a field that wants the server's native type declares
it with ``UseSqlType``. No key answers ``None``.

Each call returns a fresh dict whose values are read-only templates; the
derivation binds a dialect on a copy of the single entry it uses.
"""

from __future__ import annotations

import datetime
import decimal
import enum
import uuid
from typing import Any, Dict, Optional

from rhosocial.activerecord.backend.adapters import (
    AwareDatetime,
    BitString,
    Geometry,
    IPAddress,
    MacAddress,
    Multirange,
    Range,
    Vector,
)
from rhosocial.activerecord.backend.expression.types import (
    BooleanType,
    DateType,
    DecimalType,
    DoubleType,
    JsonType,
    TextType,
    TimestampType,
    TimestampTzType,
    TimeType,
    VarCharType,
)

from rhosocial.activerecord.backend.impl.mariadb.expression.types import (
    MariaDBBlobType,
    MariaDBGeometryType,
    MariaDBIntType,
    MariaDBTextType,
    MariaDBUUIDType,
)

# Re-exported answers, so the historical import path of this module keeps
# naming the same two classes the aggregate below composes.
from .data_type_suggestion import MariaDBDataTypeSuggestionMixin
from .specific_data_type_suggestion import MariaDBSpecificDataTypeSuggestionMixin

#: MariaDB's suggested declaration per framework-modelled Python type.
#: ``uuid.UUID`` is replaced per instance when the server is older than 10.7.
MARIADB_DATA_TYPE_SUGGESTIONS: Dict[Any, Optional[Any]] = {
    bool: BooleanType(),
    int: MariaDBIntType(),
    float: DoubleType(),
    # A bare DECIMAL is DECIMAL(10,0) on MariaDB: no fractional digits, so a
    # value like Decimal("12.34") would be rounded to 12 on the way in. Give
    # the suggestion the server's widest scale so a bare ``Decimal`` field
    # round-trips the fraction the writer supplied.
    decimal.Decimal: DecimalType(precision=65, scale=30),
    str: MariaDBTextType(),
    bytes: MariaDBBlobType(),
    bytearray: MariaDBBlobType(),
    datetime.date: DateType(),
    datetime.time: TimeType(),
    # An instant: MariaDB spells this TIMESTAMP(p) (the tz formatter shares the
    # same declaration as the naive one), so the value is aware on the wire.
    AwareDatetime: TimestampTzType(precision=3),
    datetime.datetime: TimestampType(precision=3),
    # MariaDB has no interval type; the value's text form is the carrier.
    datetime.timedelta: TextType(),
    uuid.UUID: MariaDBUUIDType(),
    dict: JsonType(),
    list: JsonType(),
    tuple: JsonType(),
    set: JsonType(),
    frozenset: JsonType(),
    enum.Enum: VarCharType(length=255),
    # -- Complex families ------------------------------------------------
    Geometry: MariaDBGeometryType(),
    # A dimension is column policy; the adapter's text form round-trips.
    Vector: TextType(),
    # BIT(n) needs a width the annotation does not carry; digits as text.
    BitString: TextType(),
    # The element type is column policy; the adapter writes JSON text.
    Range: TextType(),
    Multirange: TextType(),
    MacAddress: VarCharType(length=17),
    IPAddress: VarCharType(length=45),
}


class MariaDBDataTypeSuggestionsMixin(
    MariaDBDataTypeSuggestionMixin,
    MariaDBSpecificDataTypeSuggestionMixin,
):
    """The aggregate the dialect composes: DDL table plus its empty extra half.

    Kept under the historical name so the composition layer does not change;
    the answers themselves live in :mod:`.data_type_suggestion` and
    :mod:`.specific_data_type_suggestion`.
    """


__all__ = [
    "MARIADB_DATA_TYPE_SUGGESTIONS",
    "MariaDBDataTypeSuggestionMixin",
    "MariaDBDataTypeSuggestionsMixin",
    "MariaDBSpecificDataTypeSuggestionMixin",
]
