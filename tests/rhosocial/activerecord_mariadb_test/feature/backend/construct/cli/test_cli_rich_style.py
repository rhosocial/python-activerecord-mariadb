# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/cli/test_cli_rich_style.py
"""Style-only probes for the rich rendering path.

One per notable command: ``info``, ``query``, ``introspect`` and ``status``.
Each drives the command's own handler with a stub backend and the provider the
command builds for ``"table"``, then asserts only that a rich render reached
the console -- a table's borders, or the ANSI styling of ``info``'s text layout.
None of them asserts what the output says: the content is asserted by the
no-rich run, where the same commands print JSON.

This module is the whole with-rich test volume on purpose. ``rich`` is optional;
when it is missing every case here skips and the content run carries the suite.
"""

from argparse import Namespace

from support.rich_env import requires_rich

from rhosocial.activerecord.backend.impl.mariadb.cli import info
from rhosocial.activerecord.backend.impl.mariadb.cli import query
from rhosocial.activerecord.backend.impl.mariadb.cli import status
from rhosocial.activerecord.backend.impl.mariadb.cli.introspect import (
    _handle_introspect_sync,
)
from rhosocial.activerecord.backend.impl.mariadb.cli.output import create_provider

#: Border characters a ``box.SQUARE`` table draws around its cells.
TABLE_EDGE = ("─", "│")


def _assert_a_table_rendered(stdout: str) -> None:
    """A rendered table leaves its borders in the captured output."""
    assert [glyph for glyph in TABLE_EDGE if glyph in stdout], (
        "no table border reached the console, so rich did not render a table"
    )


class _Dialect:
    """Every capability probe this module can reach answers True."""

    def __getattr__(self, name):
        if name.startswith("supports_"):
            return lambda: True
        raise AttributeError(name)


class _Introspector:
    """One row, which is all a table needs to draw a body."""

    def list_tables(self, schema=None, include_system=False):
        return [{"name": "users"}]


class _QueryResult:
    affected_rows = 1
    duration = 0.001
    data = [{"n": 1}]


class _StatusIntrospector:
    def list_databases(self):
        return [{"name": "app"}]


class _Backend:
    """Just enough backend for the handlers: connect, dialect, introspector."""

    def __init__(self):
        self.dialect = _Dialect()
        self.introspector = _Introspector()
        self.status_introspector = _StatusIntrospector()
        self._connection = object()

    def connect(self):
        pass

    def introspect_and_adapt(self):
        pass

    def execute(self, sql):
        return _QueryResult()

    def disconnect(self):
        pass


class _StatusBackend:
    """A backend whose introspector answers the ``status`` section."""

    def __init__(self):
        self._connection = object()
        self.introspector = Namespace(status=_StatusIntrospector())

    def connect(self):
        pass

    def introspect_and_adapt(self):
        pass

    def disconnect(self):
        pass


@requires_rich
def test_info_renders_with_rich_styling(capsys):
    """``info`` lays its report out through rich's console."""
    from rhosocial.activerecord.backend.impl.mariadb.__main__ import parse_args

    info.handle(parse_args(["info", "--version", "11.4", "-v"]))
    out = capsys.readouterr().out

    assert "\x1b[" in out, "the console printed no ANSI styling"


@requires_rich
def test_query_renders_the_result_as_a_table(capsys):
    """``query`` hands the result rows to the rich provider."""
    from rhosocial.activerecord.backend.output_rich import RichOutputProvider

    provider = create_provider("table")
    query._execute_query_sync("SELECT 1 AS n", _Backend(), provider)

    assert isinstance(provider, RichOutputProvider)
    _assert_a_table_rendered(capsys.readouterr().out)


@requires_rich
def test_introspect_renders_its_listing_as_a_table(capsys):
    """``introspect`` renders the family listing through the table provider."""
    args = Namespace(
        type="tables",
        name=None,
        include_system=False,
        database="app",
        named_connection=None,
        is_async=False,
        output="table",
        rich_ascii=False,
    )
    _handle_introspect_sync(args, _Backend(), create_provider("table"))

    _assert_a_table_rendered(capsys.readouterr().out)


@requires_rich
def test_status_renders_its_section_as_a_table(capsys):
    """``status`` renders a catalogue section through the table provider."""
    args = Namespace(type="databases", output="table", verbose=0)
    status._handle_status_sync(args, _StatusBackend(), create_provider("table"))

    _assert_a_table_rendered(capsys.readouterr().out)
