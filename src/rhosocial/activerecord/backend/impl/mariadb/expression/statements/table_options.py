# src/rhosocial/activerecord/backend/impl/mariadb/expression/statements/table_options.py
"""MariaDB-specific CREATE TABLE options.

MariaDB adds table-level options that have no generic equivalent:

* ``ENGINE=<name>`` — storage engine.
* ``DEFAULT CHARSET=<name>`` — table character set.
* ``COLLATE=<name>`` — table collation.

These live on ``MariaDBCreateTableOptions`` (deriving the generic
``CreateTableOptions``) and are formatted by the MariaDB
``format_create_table_statement`` override. MariaDB implements this
independently of MySQL; the two backends never share table-option classes.
"""

from typing import TYPE_CHECKING, Any, Optional

from rhosocial.activerecord.backend.expression.statements import CreateTableOptions

from ..value_types.table_options import MariaDBRowFormat

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.dialect import SQLDialectBase


__all__ = [
    "MariaDBCreateTableOptions",
]


class MariaDBCreateTableOptions(CreateTableOptions):
    """A MariaDB CREATE TABLE options declaration extending the generic one.

    Adds the MariaDB-only ``engine`` / ``charset`` / ``collate`` /
    ``auto_increment`` / ``row_format`` / ``with_system_versioning`` options.
    """

    def __init__(
        self,
        dialect: "SQLDialectBase",
        *,
        or_replace: bool = False,
        comment: Optional[str] = None,
        engine: Optional[object] = None,
        charset: Optional[object] = None,
        collate: Optional[str] = None,
        auto_increment: Optional[int] = None,
        row_format: Optional[object] = None,
        with_system_versioning: bool = False,
    ):
        super().__init__(dialect, or_replace=or_replace, comment=comment)
        self.engine = dialect.validate_storage_engine_name(engine) if engine is not None else None
        self.charset = dialect.validate_charset_name(charset) if charset is not None else None
        self.collate = dialect.validate_collation_by_name(collate) if collate is not None else None
        if auto_increment is not None and (
            not isinstance(auto_increment, int) or auto_increment <= 0
        ):
            raise ValueError(f"auto_increment must be a positive int, got {auto_increment!r}")
        self.auto_increment = auto_increment
        self.row_format = self._normalize_row_format(row_format)
        self.with_system_versioning = bool(with_system_versioning)

    @classmethod
    def recommended(cls, dialect: "SQLDialectBase", **kwargs: Any) -> "MariaDBCreateTableOptions":
        """Create options seeded with the dialect's own engine/charset answers.

        ``engine`` comes from ``suggest_storage_engine()`` and
        ``charset``/``collate`` from ``suggest_text_encoding()``, read through
        the resolution layer so a dialect without either decision point keeps
        the server default instead of inventing a value. Any keyword passed
        here overrides the corresponding suggestion, so this is the explicit
        constructor with three defaults filled in -- the constructor itself
        keeps meaning exactly what it meant before.
        """
        from rhosocial.activerecord.backend.suggestion import (
            StorageEngineRequest,
            TextEncodingRequest,
            resolve_storage_engine_suggestion,
            resolve_text_encoding_suggestion,
        )

        seeded = {}
        engine_resolution = resolve_storage_engine_suggestion(dialect, StorageEngineRequest())
        if (
            engine_resolution.implemented
            and engine_resolution.answer is not None
            and engine_resolution.answer.selected is not None
        ):
            seeded["engine"] = engine_resolution.answer.selected.engine
        encoding_resolution = resolve_text_encoding_suggestion(dialect, TextEncodingRequest())
        if (
            encoding_resolution.implemented
            and encoding_resolution.answer is not None
            and encoding_resolution.answer.selected is not None
        ):
            selected = encoding_resolution.answer.selected
            seeded["charset"] = selected.charset
            if selected.collation is not None:
                seeded["collate"] = selected.collation
        seeded.update(kwargs)
        return cls(dialect, **seeded)

    @staticmethod
    def _normalize_row_format(value: Optional[object]) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, MariaDBRowFormat):
            return value.value
        if isinstance(value, str):
            normalized = value.upper()
            if normalized in {member.value for member in MariaDBRowFormat}:
                return normalized
            raise ValueError(f"Unsupported MariaDB ROW_FORMAT: {value!r}")
        raise TypeError(f"row_format must be MariaDBRowFormat or str, got {type(value).__name__}")
