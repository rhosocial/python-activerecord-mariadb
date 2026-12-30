# src/rhosocial/activerecord/backend/impl/mariadb/mixins/ddl/routine.py
"""MariaDB stored routine mixin.

MariaDB supports stored procedures and stored functions with extensions over
the SQL/PSM standard:

    CREATE [OR REPLACE] PROCEDURE name ([params]) body
    CREATE [OR REPLACE] PROCEDURE IF NOT EXISTS name ([params]) body
    DROP PROCEDURE [IF EXISTS] name
    CREATE [OR REPLACE] [AGGREGATE] FUNCTION name ([params]) RETURNS type body
    DROP FUNCTION [IF EXISTS] name
    CALL name([args])
"""
from typing import TYPE_CHECKING, Tuple

from ..backend import MARIADB_VERSION_BOUNDARIES
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.statements import (
        CreateFunctionStatement,
        DropFunctionStatement,
    )
    from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
        MariaDBCallStatement,
        MariaDBCreateFunctionStatement,
        MariaDBCreateProcedureStatement,
        MariaDBDropFunctionStatement,
        MariaDBDropProcedureStatement,
    )


class MariaDBRoutineMixin:
    """MariaDB stored routine (procedure / function / CALL) support."""
    # Answers no single capability question; holds members of finer domains.
    __capability_kind__ = "container"

    def supports_drop_function_cascade(self) -> bool:
        """Whether ``DROP FUNCTION ... CASCADE`` is supported.

        Measured False on 10.2 / 10.3 / 10.6 / 11.4 / 13.1rc: every version
        rejects ``DROP FUNCTION f CASCADE`` with errno 1064, sentinel rejected.
        """
        return False

    def supports_drop_function_restrict(self) -> bool:
        """Whether ``DROP FUNCTION ... RESTRICT`` is supported.

        Measured False on 10.2 / 10.3 / 10.6 / 11.4 / 13.1rc: every version
        rejects ``DROP FUNCTION f RESTRICT`` with errno 1064, sentinel
        rejected.
        """
        return False

    def _require_routine_kind(self, label: str, value, kind: type) -> None:
        """Refuse a routine object of the wrong kind before it formats.

        The two FUNCTION formatters accept either a MariaDB or a core routine
        expression and tell them apart by their declared class, so the
        expected kind is a property of the expression rather than of the
        formatter. The kind is therefore named at the call site and passed
        in, which keeps the message true of the slot the caller actually
        read.

        Args:
            label: The ``<Class>.<slot>`` the message should point at.
            value: The object about to be formatted.
            kind: The class this call site requires.

        Raises:
            TypeError: ``value`` is not an instance of ``kind``.
        """
        if not isinstance(value, kind):
            raise TypeError(
                f"{label} must be a {kind.__name__}, got {type(value).__name__}"
            )

    def _format_routine_param(self, param) -> str:
        """Format one stored-routine parameter definition.

        A param may be a plain string (``IN name TYPE``), a tuple
        ``(mode, name, type)``, or ``(name, type)``. A parameter name is
        an identifier but never a qualified one -- it lives inside the
        routine's own signature -- so it takes the identifier formatter
        rather than the qualified-name formatter.

        This is a method rather than a module-level function because it
        formats an identifier, and only the dialect formats identifiers.
        """
        if isinstance(param, tuple):
            if len(param) == 3:
                mode, name, type_sql = param
                return f"{mode} {self.format_identifier(name)} {type_sql}"
            if len(param) == 2:
                name, type_sql = param
                return f"{self.format_identifier(name)} {type_sql}"
            raise ValueError(f"Invalid parameter definition: {param!r}")
        return str(param)

    def supports_procedure(self) -> bool:
        return True

    def supports_stored_function(self) -> bool:
        return True

    def supports_call(self) -> bool:
        return True

    def supports_routine_or_replace(self) -> bool:
        """Whether CREATE OR REPLACE PROCEDURE/FUNCTION is supported.

        MariaDB 10.1.3+ supports ``CREATE OR REPLACE`` for routines.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['ROUTINE_OR_REPLACE'])

    def supports_routine_if_not_exists(self) -> bool:
        """Whether CREATE ... IF NOT EXISTS is supported.

        MariaDB 10.1.3+ supports ``CREATE PROCEDURE IF NOT EXISTS``.
        """
        return self.version_at_least(MARIADB_VERSION_BOUNDARIES['ROUTINE_IF_NOT_EXISTS'])

    def supports_aggregate_function(self) -> bool:
        """Whether CREATE AGGREGATE FUNCTION is supported (all versions)."""
        return True

    def format_create_procedure_statement(
        self,
        expr: "MariaDBCreateProcedureStatement",
    ) -> Tuple[str, tuple]:
        """Format ``CREATE [OR REPLACE] [IF NOT EXISTS] PROCEDURE name(params) body``.

        Raises:
            TypeError: ``expr.routine`` is not a Procedure. It carries its own
                format_method, so a Function would format as a well-formed
                CREATE PROCEDURE over that function's name.
        """
        from rhosocial.activerecord.backend.expression.objects import Procedure

        if not isinstance(expr.routine, Procedure):
            raise TypeError(
                f"CreateProcedureStatement.routine must be a Procedure, "
                f"got {type(expr.routine).__name__}"
            )
        expr.validate(strict=self.strict_validation)

        parts = ["CREATE"]
        if expr.or_replace:
            if not self.supports_routine_or_replace():
                raise UnsupportedFeatureError(
                    self.name,
                    "CREATE OR REPLACE PROCEDURE",
                    "OR REPLACE for routines requires MariaDB 10.1.3 or later."
                )
            parts.append("OR REPLACE")
        if expr.if_not_exists:
            if not self.supports_routine_if_not_exists():
                raise UnsupportedFeatureError(
                    self.name,
                    "CREATE PROCEDURE IF NOT EXISTS",
                    "IF NOT EXISTS for routines requires MariaDB 10.1.3 or later."
                )
            parts.append("IF NOT EXISTS")
        parts.append("PROCEDURE")
        # The routine's own name: ``app`.`get_user`` when the object carries
        # a database, ``get_user`` when the caller did not ask for one.
        # `format_procedure_object` decides, not this statement.
        procedure_sql, _ = expr.routine.to_sql()
        parts.append(procedure_sql)

        params = ", ".join(self._format_routine_param(p) for p in expr.params)
        parts.append(f"({params})")
        if expr.body:
            parts.append(expr.body)
        return " ".join(parts), ()

    def format_drop_procedure_statement(
        self,
        expr: "MariaDBDropProcedureStatement",
    ) -> Tuple[str, tuple]:
        """Format ``DROP PROCEDURE [IF EXISTS] name``.

        Raises:
            TypeError: ``expr.routine`` is not a Procedure.
        """
        from rhosocial.activerecord.backend.expression.objects import Procedure

        if not isinstance(expr.routine, Procedure):
            raise TypeError(
                f"DropProcedureStatement.routine must be a Procedure, "
                f"got {type(expr.routine).__name__}"
            )
        expr.validate(strict=self.strict_validation)
        parts = ["DROP PROCEDURE"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        procedure_sql, _ = expr.routine.to_sql()
        parts.append(procedure_sql)
        return " ".join(parts), ()

    def format_create_function_statement(
        self,
        expr: "CreateFunctionStatement",
    ) -> Tuple[str, tuple]:
        """Format the core SQL/PSM ``CREATE FUNCTION`` statement.

        The core node names its routine through ``function`` and its
        parameters as ``{"name": ..., "type": ...}`` mappings. MariaDB's own
        stored-function node is a distinct kind and formats through
        ``format_mariadb_create_function_statement``.

        The node carries one optional modifier, ``OR REPLACE``; the MariaDB
        modifiers (``IF NOT EXISTS``, ``DETERMINISTIC``, ``AGGREGATE``) have
        no field here, so this formatter never formats them.

        Raises:
            UnsupportedFeatureError: ``or_replace`` is set below the 10.1.3
                floor.
            TypeError: The node is not a core ``CreateFunctionStatement``, or
                the named routine is not a Function. A Procedure carries its
                own format_method and would format as a well-formed
                CREATE FUNCTION over the procedure's name.
        """
        from rhosocial.activerecord.backend.expression.statements import (
            CreateFunctionStatement,
        )
        from rhosocial.activerecord.backend.expression.objects import Function

        # Every node reaching this formatter derives from ``BaseExpression``,
        # which declares ``validate``, so the call is unconditional.
        expr.validate(strict=self.strict_validation)
        if not isinstance(expr, CreateFunctionStatement):
            raise TypeError(
                "format_create_function_statement takes a "
                f"CreateFunctionStatement, got {type(expr).__name__}"
            )
        self._require_routine_kind(
            "CreateFunctionStatement.function",
            expr.function,
            Function,
        )
        function_sql, _ = expr.function.to_sql()
        param_strs = []
        for p in expr.parameters:
            name = p.get("name", "")
            param_type = p.get("type", "")
            if name and param_type:
                param_strs.append(f"{self.format_identifier(name)} {param_type}")
            elif param_type:
                param_strs.append(param_type)
        parts = ["CREATE"]
        if expr.or_replace:
            if not self.supports_routine_or_replace():
                raise UnsupportedFeatureError(
                    self.name,
                    "CREATE OR REPLACE FUNCTION",
                    "OR REPLACE for routines requires MariaDB 10.1.3 or later."
                )
            parts.append("OR REPLACE")
        parts.append("FUNCTION")
        parts.append(function_sql)
        parts.append(f"({', '.join(param_strs)})")
        if expr.returns:
            parts.append(f"RETURNS {expr.returns}")
        if expr.body:
            parts.append(expr.body)
        return " ".join(parts), ()

    def format_mariadb_create_function_statement(
        self,
        expr: "MariaDBCreateFunctionStatement",
    ) -> Tuple[str, tuple]:
        """Format MariaDB's stored/aggregate ``CREATE FUNCTION``.

        The node names its routine through ``routine``, carries ``params``
        and the MariaDB-only modifiers (``OR REPLACE``, ``IF NOT EXISTS``,
        ``DETERMINISTIC``, ``AGGREGATE``). Core's portable SQL/PSM node is a
        distinct kind and formats through ``format_create_function_statement``.

        Each modifier is appended in MariaDB's grammar order, and each
        version-gated one is refused here, before the SQL is assembled.

        Raises:
            UnsupportedFeatureError: ``or_replace`` / ``if_not_exists`` is set
                below the 10.1.3 floor.
            TypeError: The node is not a MariaDB routine expression, or the
                named routine is not a Function. A Procedure carries its own
                format_method and would format as a well-formed
                CREATE FUNCTION over the procedure's name.
        """
        from rhosocial.activerecord.backend.expression.objects import Function
        from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
            MariaDBRoutineExpression,
        )

        expr.validate(strict=self.strict_validation)
        if not isinstance(expr, MariaDBRoutineExpression):
            raise TypeError(
                "format_mariadb_create_function_statement takes a "
                f"MariaDBRoutineExpression, got {type(expr).__name__}"
            )
        self._require_routine_kind(
            "CreateFunctionStatement.routine",
            expr.routine,
            Function,
        )
        function_sql, _ = expr.routine.to_sql()
        parts = ["CREATE"]
        if expr.or_replace:
            if not self.supports_routine_or_replace():
                raise UnsupportedFeatureError(
                    self.name,
                    "CREATE OR REPLACE FUNCTION",
                    "OR REPLACE for routines requires MariaDB 10.1.3 or later."
                )
            parts.append("OR REPLACE")
        if expr.if_not_exists:
            if not self.supports_routine_if_not_exists():
                raise UnsupportedFeatureError(
                    self.name,
                    "CREATE FUNCTION IF NOT EXISTS",
                    "IF NOT EXISTS for routines requires MariaDB 10.1.3 or later."
                )
            parts.append("IF NOT EXISTS")
        if expr.aggregate:
            parts.append("AGGREGATE")
        parts.append("FUNCTION")
        parts.append(function_sql)
        parts.append(f"({', '.join(self._format_routine_param(p) for p in expr.params)})")
        if expr.returns:
            parts.append(f"RETURNS {expr.returns}")
        if expr.deterministic:
            parts.append("DETERMINISTIC")
        if expr.body:
            parts.append(expr.body)
        return " ".join(parts), ()

    def format_drop_function_statement(
        self,
        expr: "DropFunctionStatement",
    ) -> Tuple[str, tuple]:
        """Format the core SQL/PSM ``DROP FUNCTION`` statement.

        The core node names the routine through ``function`` and declares
        ``cascade`` / ``restrict``. MariaDB's own node is a distinct kind and
        formats through ``format_mariadb_drop_function_statement``.

        Raises:
            UnsupportedFeatureError: ``cascade`` or ``restrict`` is set, which
                MariaDB rejects in every measured version.
            TypeError: The node is not a core ``DropFunctionStatement``, or
                the named routine is not a Function.
        """
        from rhosocial.activerecord.backend.expression.statements import (
            DropFunctionStatement,
        )
        from rhosocial.activerecord.backend.expression.objects import Function

        expr.validate(strict=self.strict_validation)
        if not isinstance(expr, DropFunctionStatement):
            raise TypeError(
                "format_drop_function_statement takes a "
                f"DropFunctionStatement, got {type(expr).__name__}"
            )
        self._require_routine_kind(
            "DropFunctionStatement.function",
            expr.function,
            Function,
        )
        function_sql, _ = expr.function.to_sql()
        parts = ["DROP FUNCTION"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        parts.append(function_sql)
        # The DROP FUNCTION form has no dependent-object behavior on MariaDB:
        # both spellings of the cascade pair are measured rejected (errno 1064
        # on 10.2 / 10.3 / 10.6 / 11.4 / 13.1rc, sentinel rejected), so each is
        # refused by name through its own probe rather than dropped.
        if expr.cascade or expr.restrict:
            if expr.cascade:
                if not self.supports_drop_function_cascade():
                    raise UnsupportedFeatureError(
                        self.name,
                        "DROP FUNCTION CASCADE",
                        f"{self.name} does not support DROP FUNCTION CASCADE.",
                    )
                parts.append("CASCADE")
            else:
                if not self.supports_drop_function_restrict():
                    raise UnsupportedFeatureError(
                        self.name,
                        "DROP FUNCTION RESTRICT",
                        f"{self.name} does not support DROP FUNCTION RESTRICT.",
                    )
                parts.append("RESTRICT")
        return " ".join(parts), ()

    def format_mariadb_drop_function_statement(
        self,
        expr: "MariaDBDropFunctionStatement",
    ) -> Tuple[str, tuple]:
        """Format MariaDB's stored/aggregate ``DROP FUNCTION``.

        The node names the routine through ``routine`` and carries no
        dependent-object flags: there is no ``cascade`` / ``restrict`` field
        to honour, and MariaDB rejects both spellings anyway. Core's portable
        node is a distinct kind and formats through
        ``format_drop_function_statement``.

        Raises:
            TypeError: The node is not a MariaDB routine expression, or the
                named routine is not a Function.
        """
        from rhosocial.activerecord.backend.expression.objects import Function
        from rhosocial.activerecord.backend.impl.mariadb.expression.statements import (
            MariaDBRoutineExpression,
        )

        expr.validate(strict=self.strict_validation)
        if not isinstance(expr, MariaDBRoutineExpression):
            raise TypeError(
                "format_mariadb_drop_function_statement takes a "
                f"MariaDBRoutineExpression, got {type(expr).__name__}"
            )
        self._require_routine_kind(
            "DropFunctionStatement.routine",
            expr.routine,
            Function,
        )
        function_sql, _ = expr.routine.to_sql()
        parts = ["DROP FUNCTION"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        parts.append(function_sql)
        return " ".join(parts), ()

    def format_call_statement(
        self,
        expr: "MariaDBCallStatement",
    ) -> Tuple[str, tuple]:
        """Format ``CALL name([args])``.

        Raises:
            TypeError: ``expr.procedure`` is not a Procedure.
        """
        from rhosocial.activerecord.backend.expression.objects import Procedure

        if not isinstance(expr.procedure, Procedure):
            raise TypeError(
                f"MariaDBCallStatement.procedure must be a Procedure, "
                f"got {type(expr.procedure).__name__}"
            )
        expr.validate(strict=self.strict_validation)
        # ``args`` takes expressions and host values alike: an expression is
        # asserted by its declared base (``BaseExpression``) rather than
        # sniffed for a method, ``None`` is the NULL keyword, and any other
        # host value is bound behind a placeholder.
        from rhosocial.activerecord.backend.expression.bases import BaseExpression

        params = []
        arg_parts = []
        for arg in expr.args:
            if isinstance(arg, BaseExpression):
                sql, p = arg.to_sql()
                arg_parts.append(sql)
                params.extend(p)
            elif arg is None:
                arg_parts.append("NULL")
            else:
                arg_parts.append(self.get_parameter_placeholder())
                params.append(arg)
        # ``CALL`` names a procedure, which is a routine object: the database
        # slot is part of the name, so it formats like any other qualified
        # name rather than being concatenated here.
        procedure_sql, _ = expr.procedure.to_sql()
        parts = ["CALL", procedure_sql, f"({', '.join(arg_parts)})"]
        return " ".join(parts), tuple(params)
