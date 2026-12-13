# tests/rhosocial/activerecord_mariadb_test/feature/backend/construct/cli/test_info_command.py
"""The MariaDB ``info`` command is the shared command plus a MariaDB adapter.

The vocabulary, rendering and exit codes are the shared module's contract and
are covered by the core tests. These assertions are about the MariaDB answers:
the adapter maps the existing family table, the vendor family is
``MariaDB-specific``, and the default card, named sections, JSON envelope and
usage errors all come out of the shared command.
"""

from __future__ import annotations

import io
import json

import pytest

from rhosocial.activerecord.backend.cli import info as info_cli
from rhosocial.activerecord.backend.cli import partition as partition_cli
from rhosocial.activerecord.backend.impl.mariadb.__main__ import parse_args
from rhosocial.activerecord.backend.impl.mariadb.cli import info as backend_info
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect


def _run(argv):
    args = parse_args(["info", *argv])
    out = io.StringIO()
    code = info_cli.run(args, backend_info.ADAPTER, out=out)
    return code, out.getvalue()


def _json(argv):
    code, output = _run([*argv, "-o", "json"])
    assert code == info_cli.EXIT_ACTION
    return json.loads(output)


# ---------------------------------------------------------------------------
# adapter mapping
# ---------------------------------------------------------------------------
def test_the_adapter_maps_the_existing_family_table():
    assert backend_info.ADAPTER.protocol_families() is backend_info.PROTOCOL_FAMILY_GROUPS
    assert backend_info.ADAPTER.vendor_protocols() == list(backend_info.VENDOR_PROTOCOLS)


def test_the_vendor_protocols_are_mariadbs_own():
    from rhosocial.activerecord.backend.impl.mariadb import protocols

    for protocol in backend_info.VENDOR_PROTOCOLS:
        module = getattr(protocol, "__module__", "")
        assert module == protocols.__name__ or module.startswith(protocols.__name__ + ".")


# ---------------------------------------------------------------------------
# the default identity card
# ---------------------------------------------------------------------------
def test_the_default_card_is_short_and_identifies_the_backend():
    code, output = _run([])
    assert code == info_cli.EXIT_ACTION
    lines = [line for line in output.splitlines() if line.strip()]
    assert len(lines) <= 10, "the identity card must stay short:\n" + output
    for label in (
        "backend:",
        "dialect:",
        "version:",
        "connection:",
        "protocol families:",
        "capability groups:",
        "partition:",
    ):
        assert label in output, f"the card omits {label}:\n{output}"
    assert "MariaDB" in output


def test_the_card_as_json_is_one_identity_object():
    card = _json([])
    assert set(card) == {"backend", "dialect", "version", "connection", "counts", "partition"}
    assert card["backend"] == "MariaDB"
    assert card["counts"]["protocol_families"] == len(backend_info.PROTOCOL_FAMILY_GROUPS) + 1
    partition = _json(["partition"])["partition"]
    assert card["partition"]["operations"] == len(partition["operations"])
    assert card["partition"]["implemented"] == sum(
        1 for row in partition["operations"] if row["implemented"]
    )


# ---------------------------------------------------------------------------
# named sections
# ---------------------------------------------------------------------------
def test_the_version_section_is_the_simulated_default():
    assert _json(["version"])["version"] == {
        "version": "10.11.0",
        "tuple": [10, 11, 0],
        "source": "simulated",
    }


def test_version_override_is_simulated():
    assert _json(["version", "--version", "11.4.2"])["version"] == {
        "version": "11.4.2",
        "tuple": [11, 4, 2],
        "source": "simulated",
    }


def test_the_connection_section_reports_the_target_without_secrets():
    connection = _json(["connection"])["connection"]
    assert connection["target"] == "localhost:3306"
    assert connection["connected"] is False
    assert "password" not in connection
    assert "secret" not in json.dumps(connection).lower()


def test_the_json_envelope_holds_only_the_requested_sections():
    payload = _json(["connection", "version"])
    assert list(payload) == [
        "version",
        "connection",
    ], "sections must print in canonical order and nothing else may appear"


@pytest.mark.parametrize("argv", (["all"], ["--all"]))
def test_all_expands_to_every_section(argv):
    payload = _json(argv)
    assert list(payload) == list(info_cli.SECTIONS)


@pytest.mark.parametrize("argv", (["bogus"], ["--bogus"]))
def test_an_unknown_section_or_flag_is_a_usage_error(argv):
    with pytest.raises(SystemExit) as excinfo:
        parse_args(["info", *argv])
    assert excinfo.value.code == 2


# ---------------------------------------------------------------------------
# capabilities and protocols
# ---------------------------------------------------------------------------
def test_a_capability_group_can_be_selected():
    full = _json(["capabilities"])["capabilities"]
    group = next(iter(full["groups"]))
    selected = _json(["capabilities", "--group", group])["capabilities"]
    assert list(selected["groups"]) == [group]
    assert selected["missing_groups"] == []
    assert selected["totals"]["groups"] == 1


def test_an_unknown_capability_group_is_reported_not_dropped():
    code, output = _run(["capabilities", "--group", "generic:not-a-group"])
    assert code == info_cli.EXIT_ACTION
    assert "not supported by this backend: group generic:not-a-group" in output


def test_the_vendor_family_is_mariadb_specific():
    section = _json(["protocols"])["protocols"]
    assert "MariaDB-specific" in section["families"]
    assert set(section["families"]["MariaDB-specific"]) == {
        protocol.__name__ for protocol in backend_info.VENDOR_PROTOCOLS
    }


def test_a_protocol_family_can_be_selected():
    full = _json(["protocols"])["protocols"]
    family = next(iter(full["families"]))
    selected = _json(["protocols", "--family", family])["protocols"]
    assert list(selected["families"]) == [family]
    assert selected["missing_families"] == []


def test_an_unknown_protocol_family_is_reported_not_dropped():
    code, output = _run(["protocols", "--family", "No Such Family"])
    assert code == info_cli.EXIT_ACTION
    assert "not supported by this backend: family No Such Family" in output


def test_protocol_member_detail_is_hidden_by_default():
    plain = _json(["protocols"])["protocols"]
    detailed = _json(["protocols", "-v"])["protocols"]
    plain_entries = [entry for family in plain["families"].values() for entry in family.values()]
    detailed_entries = [
        entry for family in detailed["families"].values() for entry in family.values()
    ]
    assert all("methods" not in entry for entry in plain_entries)
    assert any("methods" in entry for entry in detailed_entries)


# ---------------------------------------------------------------------------
# partition
# ---------------------------------------------------------------------------
def test_the_partition_section_equals_the_partition_cli_payload():
    expected = partition_cli._status_payload(MariaDBDialect(version=(10, 11, 0)))
    assert _json(["partition"])["partition"] == expected


# ---------------------------------------------------------------------------
# suggestions
# ---------------------------------------------------------------------------
def test_suggestions_are_grouped_and_explained():
    payload = _json(["suggestions"])["suggestions"]
    assert payload, "MariaDB implements suggestion protocols"
    families = payload["families"]
    for category, entries in families.items():
        assert category in info_cli.SUGGESTION_CATEGORY_ORDER
        assert entries
        for entry in entries:
            assert entry["explanation"]
            assert "\n" not in entry["explanation"]

    code, text = _run(["suggestions"])
    assert code == info_cli.EXIT_ACTION
    for category in families:
        assert category + " (" in text
