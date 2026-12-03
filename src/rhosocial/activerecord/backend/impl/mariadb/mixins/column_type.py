# src/rhosocial/activerecord/backend/impl/mariadb/mixins/column_type.py
"""MariaDB's answer to "which column class does this Python type mean here".

This is the **column** half of the column-type protocol (the DDL half is
:mod:`..suggestion.data_type_suggestions`), and it answers a different question from storage. A
column class says what a value can *do*; how it is stored is the DDL layer's
separate decision. That separation is why MariaDB's one famous divergence from
MySQL does not show up in this table at all -- see the ``dict`` entry below.

The table answers every entry of the framework's Python types -- the common
scalars, containers and value families, plus the complex families core now
models -- because an entry left out is
indistinguishable from one nobody thought about. Where MariaDB genuinely has
no column class for an entry the answer is ``None`` -- the last resort, and the
one that makes a refusal distinguishable from an oversight -- which resolution
turns into a definition-time failure naming ``UseColumnType``. The six complex
families are answered, because their core classes promise only the surface
every column has; the one remaining refusal is ``dict`` below MariaDB 10.2.
Their storage is a separate question, answered in
:mod:`..suggestion.data_type_suggestions`.

**MariaDB is not MySQL; the facts below are not translatable between them.**

* ``JSON`` is **not** a native type here. It is an alias for
  ``LONGTEXT COLLATE utf8mb4_bin``, and from 10.4.3 the server silently adds
  ``CHECK (json_valid(...))`` to it. Measured across nine wired servers
  (10.2.44 through 13.1.1): ``information_schema.COLUMNS.COLUMN_TYPE`` always
  reads back ``longtext``, never ``json`` -- see
  ``secondary-gaps-investigation.md`` §2 R5 and §5 item 5. The *column* answer
  is still :class:`JSONColumn`, because a column class is about operations and
  MariaDB's JSON function family is real; which storage word carries it is
  :meth:`MariaDBDialect.suggest_data_types`'s business, and a table here
  naming ``LONGTEXT`` instead would be answering a question nobody asked.
* ``UUID`` **is** native from 10.7 (MySQL has no UUID type at all and
  substitutes ``BINARY(16)``). That difference lives entirely on the storage
  side: the column answer is :class:`UUIDColumn` either way, because a UUID
  carries the same operations -- equality and ``IN`` -- wherever it lives. The
  10.7 gate is therefore deliberately **absent** from this table; putting it
  here would make the column class flip on a storage fact, which is the exact
  confusion the two-layer split exists to prevent.
* ``YEAR(2)``, ``ZEROFILL``, display widths and ``REF_SYSTEM_ID`` differ from
  MySQL too, but none of them reaches this table: they are all storage-word
  facts with no operation surface.

Evidence for the version gates is in ``.claude/plan/2026-10-08/``
(``suggested-pairing-json.md`` §"发现" item 7, ``suggested-pairing-array.md``
§"发现" item 5, and this repository's ``secondary-gaps-investigation.md``
§5), all of it measured against live servers rather than read off a manual.
"""

import datetime
import decimal
import enum
import uuid
from typing import Any, Dict, Optional, Type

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
from rhosocial.activerecord.backend.expression.column_types import (
    BinaryColumn,
    BitStringColumn,
    BooleanColumn,
    ColumnBase,
    GeometryColumn,
    IntegerColumn,
    IntervalColumn,
    IPAddressColumn,
    JSONColumn,
    MacAddressColumn,
    MultirangeColumn,
    NumericColumn,
    RangeColumn,
    StringColumn,
    TimestampColumn,
    UUIDColumn,
    VectorColumn,
)

from ..suggestion.column_type_suggestion import MariaDBColumnTypeSuggestionMixin

#: MariaDB's complete answer for every entry of the framework's common types.
#:
#: The three entries where the measurement says more than the portable
#: baseline does:
#:
#: ``float`` / ``decimal.Decimal``
#:     :class:`NumericColumn`. MariaDB stores ``FLOAT`` and ``DECIMAL`` as
#:     distinct types and their arithmetic differs (a ``DECIMAL`` is exact, a
#:     ``FLOAT`` is not), so the two were once named by two column classes.
#:     The framework now carries one numeric column class, which is the honest
#:     description of the *operations* -- comparison and arithmetic are the
#:     same either way -- while the exactness the two storage types differ in
#:     is a value-layer and DataType concern, not an operation surface.
#:
#: ``dict`` / ``list`` / ``tuple`` / ``set`` / ``frozenset``
#:     :class:`JSONColumn`, all five. MariaDB implements **no array type at
#:     all** -- SQL:2016 arrays are a constructed type MariaDB does not
#:     provide, so a column cannot be declared ``INT[]``. The operations
#:     those values can carry (length, element access, containment,
#:     whole-column equality) are all reachable through the JSON path
#:     family, which is measured working from 10.5, so
#:     :class:`~...column_types.ArrayColumn` -- whose whole surface is
#:     ``array_length`` / ``unnest`` over a *native* array -- would name
#:     operations this server answers by refusing.
#:     ``MariaDBArrayMixin`` already says as much in its own error:
#:     "MariaDB does not support native array types. Use JSON arrays
#:     instead."
#:
#: ``datetime.timedelta``
#:     :class:`IntervalColumn`. ``INTERVAL`` on MariaDB is an *expression*
#:     keyword (``INTERVAL 1 DAY`` inside ``DATE_ADD``) and never a column
#:     type, so a span has to be stored as a number of seconds or as its
#:     character form -- a storage choice, not the value's family. The class
#:     promises no arithmetic, so it names the span honestly on both MariaDB
#:     and the backends that do have a native interval type.
#:
#: ``uuid.UUID``
#:     :class:`UUIDColumn` on **every** supported version, including those
#:     below 10.7 where the server has no UUID type. MariaDB's native UUID
#:     from 10.7 (``secondary-gaps-investigation.md`` §2 R1; measured:
#:     10.6.28 rejects ``UUID`` with errno 4161, 11.4.13 and later accept
#:     it) changes what the column is *stored as* and nothing about what it
#:     can do, so gating it here would move the answer for a storage
#:     reason. Compare MySQL, which has no UUID type on any version.
MARIADB_COLUMN_TYPES: Dict[Any, Optional[Type[ColumnBase]]] = {
    bool: BooleanColumn,
    int: IntegerColumn,
    float: NumericColumn,
    decimal.Decimal: NumericColumn,
    str: StringColumn,
    bytes: BinaryColumn,
    bytearray: BinaryColumn,
    datetime.date: TimestampColumn,
    datetime.time: TimestampColumn,
    AwareDatetime: TimestampColumn,
    datetime.datetime: TimestampColumn,
    datetime.timedelta: IntervalColumn,
    uuid.UUID: UUIDColumn,
    dict: JSONColumn,
    list: JSONColumn,
    tuple: JSONColumn,
    set: JSONColumn,
    frozenset: JSONColumn,
    enum.Enum: StringColumn,
    # -- Complex families ------------------------------------------------
    # Their core classes promise only the surface every column has -- alias,
    # null tests, casting and collation -- because no distance, containment,
    # overlap, bitwise or similarity operation is spelled the same way on
    # every backend. Richer family operations belong to a
    # MariaDB-named subclass in this backend's extra table. Storage is
    # answered in ``suggestion/data_type_suggestions.py``.
    Geometry: GeometryColumn,
    Vector: VectorColumn,
    BitString: BitStringColumn,
    Range: RangeColumn,
    Multirange: MultirangeColumn,
    MacAddress: MacAddressColumn,
    IPAddress: IPAddressColumn,
}


class MariaDBColumnTypeMixin(MariaDBColumnTypeSuggestionMixin):
    """MariaDB's full framework-committed column-type table, and its narrowing.

    Composed into :class:`~...dialect.MariaDBDialect` ahead of core's mixins,
    so its :meth:`suggest_column_types` is the one a model layer reaches.

    The answer itself lives in
    :class:`~...suggestion.column_type_suggestion.MariaDBColumnTypeSuggestionMixin`;
    this class keeps the historical name and the table constant here.
    """


__all__ = ["MARIADB_COLUMN_TYPES", "MariaDBColumnTypeMixin"]
