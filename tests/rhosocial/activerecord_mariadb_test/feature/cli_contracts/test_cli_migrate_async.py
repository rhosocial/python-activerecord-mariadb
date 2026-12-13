# tests/rhosocial/activerecord_mariadb_test/feature/cli_contracts/test_cli_migrate_async.py
"""Bridge to the shared ``feature/cli`` migrate contract."""
from rhosocial.activerecord.testsuite.feature.cli.test_cli_migrate_async import *  # noqa: F401,F403

from support.rich_env import no_rich

# The shared contract asserts the printed JSON, so it belongs to the
# no-rich run; the with-rich run keeps only the style probes.
pytestmark = no_rich
