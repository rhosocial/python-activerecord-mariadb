# Command-Line Interface

The MariaDB backend ships a standalone CLI. Installing the package registers
the `rhosocial-activerecord-mariadb` script (`[project.scripts]` in
`pyproject.toml`), and the module entry point is equivalent:

```bash
rhosocial-activerecord-mariadb <command> [options]
python -m rhosocial.activerecord.backend.impl.mariadb <command> [options]
```

Run `--help` on the entry point or on any subcommand for the full option set.

## Commands

| Command | Purpose | Needs a connection |
|---------|---------|--------------------|
| `info` | Environment and capability-surface report | Optional |
| `query` | Execute one SQL statement and print the result | Yes |
| `introspect` | Read the catalogue and the data families | Yes |
| `status` | Read live server configuration and state | Yes |
| `partition` | Partition plans, the CREATE/DROP TABLE lifecycle, capability matrix | Yes |
| `named-expression` | Run a named expression defined in Python | Depends on the action |
| `named-procedure` | Run a named procedure defined in Python | Depends on the action |
| `named-procedure-graph` | Run a graph of named procedures (DAG) | Depends on the action |
| `named-migration` | Run a named migration UP or DOWN | Depends on the action |
| `named-connection` | List, show or preview named connections | No |

## Common arguments

The connection and output arguments below are shared by `query`, `introspect`,
`status` and the named commands that execute against a database. `info` takes
the connection arguments but treats a connection as optional; `named-connection`
takes none of them.

| Argument | Default | Description |
|----------|---------|-------------|
| `--host` | `localhost` (env `MARIADB_HOST`) | Database host |
| `--port` | `3306` (env `MARIADB_PORT`) | Database port |
| `--database` | — (env `MARIADB_DATABASE`) | Database name. Required by `introspect` and `status` unless `--named-connection` is given; optional for `query` and `info` |
| `--user` | `root` (env `MARIADB_USER`) | User name |
| `--password` | empty (env `MARIADB_PASSWORD`) | Password |
| `--charset` | `utf8mb4` (env `MARIADB_CHARSET`) | Connection charset, sent as `SET NAMES` |
| `--ssl` | `auto` | `auto`, `require`, `verify-ca`, `verify-full` or `disabled`. `disabled` turns TLS off; the other values leave the connector's default TLS settings in place. Certificate material and verification flags belong to `MariaDBConnectionConfig`, not to this switch |
| `--async` | off | Use the asynchronous backend. `info` accepts the flag but computes its report synchronously, since it runs no queries |
| `--named-connection QUALIFIED_NAME` | — | Resolve a connection saved in a Python module, e.g. `myapp.connections.prod_db` |
| `--conn-param KEY=VALUE` | — | Override a key in the resolved named connection. Repeatable; applied only when `--named-connection` is used |
| `-o, --output` | `table` | Output format (see below) |
| `--rich-ascii` | off | ASCII instead of Unicode borders for rich tables |

A named connection takes precedence over the explicit flags: with
`--named-connection`, the saved configuration (plus any `--conn-param`
overrides) is used; without it, the `--host`/`--port`/... flags, then their
defaults, are used.

MariaDB has one namespace level and calls it a database, so there is no
`--schema` flag: `--database` is both the database to connect to and the one to
read.

## Output formats

`-o` / `--output` selects how a result is rendered:

| Format | Rendering | Requires `rich` |
|--------|-----------|-----------------|
| `table` | Human-readable table (default) | Yes, otherwise falls back to JSON |
| `json` | JSON array or object | No |
| `csv` | Comma-separated values | No |
| `tsv` | Tab-separated values | No |

`info` offers only `table` and `json`: csv/tsv would advertise two renderings of
a single object. `status all` falls back to JSON when asked for csv or tsv,
because the overview is nested rather than tabular.

`rich` is an optional dependency. With it installed, `table` draws a bordered
table; without it, `table` produces the same JSON object, so no command fails
for a missing display dependency. `--rich-ascii` changes the border characters
only.

## `info` — environment and capability surface

`info` builds a `MariaDBDialect` and can answer without a server. It reports
what the framework believes the engine can do, not what a particular server
currently holds.

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info
python -m rhosocial.activerecord.backend.impl.mariadb info -v
python -m rhosocial.activerecord.backend.impl.mariadb info -vv
python -m rhosocial.activerecord.backend.impl.mariadb info -o json
```

| Argument | Default | Description |
|----------|---------|-------------|
| `--version` | `10.11.0` | Version to report for when no server is connected |
| `-v` | off | Expand the capability groups (one family per line) |
| `-vv` | off | Add a line per member: answer, provenance and the declaring class |
| `-o` | `table` | `table` or `json` |

If `--database` (or `--named-connection`) is supplied, `info` *tries* to
connect. A failed attempt is written to stderr and the command still answers from
the class:

```text
Could not connect to database for introspection: ...
Using default values for dialect information.
```

Without a connection the report describes the version named on `--version`.
Once connected it is adapted to the live server, so the answer can differ for the
same question.

The `json` report has these sections:

| Section | Content |
|---------|---------|
| `database` | Backend type, version, `version_tuple`, `connected` |
| `server` | Version, server variables and their `source`, `connected`. Variables normally come from `SHOW VARIABLES`; offline they are empty with a note |
| `features` | Backend-specific extras |
| `capabilities` | Support matrix per protocol family: `supported`, `total`, `percentage`, `origin` |
| `capability_surface` | The group-level view: generic and specific groups, provenance and differences; `member_detail` is included only at `-vv` |
| `suggestions` | The `*SuggestionSupport` protocols the dialect implements |
| `protocols` | Compatibility alias of `capabilities` |

`-v` changes the rendered table; it does not change `-o json` output, where the
data is already present.

## `query` — execute SQL

```bash
python -m rhosocial.activerecord.backend.impl.mariadb query \
    --host localhost --database shop "SELECT * FROM orders LIMIT 10"
python -m rhosocial.activerecord.backend.impl.mariadb query \
    --database shop -f query.sql
```

The statement can be the positional `sql` argument, `-f`/`--file`, or stdin
(when stdin is not a terminal). One statement runs per invocation; a trailing
semicolon is allowed, and any other semicolon is refused (the check does not
parse the SQL). `query` does not require `--database` — a statement that needs
no schema, such as `SELECT 1`, can run against the server alone.

Specific arguments: `-f FILE`, `--log-level` (default `INFO`), `--rich-ascii`.
Connection and output failures exit `1`.

## `introspect` — read the catalogue

```bash
python -m rhosocial.activerecord.backend.impl.mariadb introspect tables --database shop
python -m rhosocial.activerecord.backend.impl.mariadb introspect columns orders --database shop
python -m rhosocial.activerecord.backend.impl.mariadb introspect views user_summary --database shop
```

```text
introspect <TYPE> [NAME] [OPTIONS]
```

`--database` is required unless `--named-connection` supplies it. There is no
`--schema`: the run asks about the database it connected to.

The twenty-one types, in the order `--help` lists them:

| Type | Reads | `NAME` | Gate |
|------|-------|--------|------|
| `tables` | `information_schema.TABLES` | refused | Always answers |
| `views` | `information_schema.VIEWS` | optional (view) | Always answers |
| `columns` | `information_schema.COLUMNS` | required (table) | Always answers |
| `indexes` | `information_schema.STATISTICS` | required (table) | Always answers |
| `foreign-keys` | `information_schema.KEY_COLUMN_USAGE` | required (table) | Always answers |
| `triggers` | `information_schema.TRIGGERS` | optional (table) | Always answers |
| `database` | `information_schema.SCHEMATA`, variables | refused | Always answers |
| `sequences` | `information_schema.SEQUENCES` | optional (sequence) | MariaDB 10.3+ |
| `table-options` | `information_schema.TABLES` | optional (table) | Always answers |
| `partitions` | `information_schema.PARTITIONS` | required (table) | Always answers |
| `routines` | `information_schema.ROUTINES`/`PARAMETERS` | optional (routine) | Always answers |
| `constraints` | `information_schema.TABLE_CONSTRAINTS`/`CHECK_CONSTRAINTS` | required (table) | MariaDB 10.2.1+ |
| `unused-indexes` | — | refused | Refused: MariaDB keeps no per-index counter |
| `table-stats` | — | refused | Refused: MariaDB keeps no per-table access counter |
| `runtime` | `performance_schema.setup_instruments` | refused | MariaDB 10.5+ (performance schema) |
| `index-stats` | — | refused | Refused: MariaDB keeps no per-index use counter |
| `dependencies` | `information_schema.REFERENTIAL_CONSTRAINTS` | optional (table) | Always answers |
| `ddl` | `SHOW CREATE TABLE` (native) | required (table) | Always answers |
| `column-profiles` | row aggregates over the table | required (table) | Always answers |
| `value-samples` | `GROUP BY` over the column | required (table) | Always answers |
| `join-coverage` | `COUNT(DISTINCT ...)` on both sides | refused | Always answers |

`NAME` is required where the type describes one table's children (`columns`,
`indexes`, `foreign-keys`, `partitions`, `constraints`, `ddl`, `column-profiles`,
`value-samples`), optional for the catalogue families that can also answer for
one member (`views`, `triggers`, `sequences`, `table-options`, `routines`,
`dependencies`), and refused for families that answer for the whole database
(`tables`, `database`, `unused-indexes`, `table-stats`, `runtime`, `index-stats`,
`join-coverage`). A name a type cannot use is an error (exit 2), never a
silently ignored argument.

At 10.11, eighteen of the twenty-one answer. `sequences` and `constraints`
answer from their version floors, and `runtime` from 10.5; `unused-indexes`,
`table-stats` and `index-stats` answer `False` on every MariaDB release and
are refused with exit 2 after connecting:

```text
Error: sequences introspection is not supported by this server
```

Type-specific options: `--column` and `--limit` for `value-samples`;
`--left-table`, `--left-column`, `--right-table`, `--right-column` for
`join-coverage`. `--include-system` adds MariaDB's own metadata databases to
`tables`. A type-specific option supplied to a type that does not read it is
also refused rather than ignored.

Exit codes are split for scripts: `0` answered, `1` the run failed (connection,
query, or a missing `--database`), `2` the request cannot be served here (an
unknown type, a name the type refuses, a stray option, or a capability the
server answers `False`). Read-only throughout.

## `status` — live configuration and state

```bash
python -m rhosocial.activerecord.backend.impl.mariadb status all \
    --host 127.0.0.1 --port 3306 --database shop --user root --password secret
```

`--database` is required unless `--named-connection` supplies it. The positional
type is one of nine:

| Type | Content |
|------|---------|
| `all` | Complete overview (default): version, session, connections, storage, databases, users, binary log and replication |
| `config` | Configuration variables from `SHOW VARIABLES` |
| `performance` | Status counters from `SHOW STATUS` |
| `connections` | `Threads_connected` against `max_connections` |
| `storage` | Data and index bytes as `information_schema` reports them (estimates, not file sizes) |
| `databases` | Databases with size, table count and view count |
| `users` | User accounts |
| `binlog` | Binary-log variables, plus `SHOW MASTER STATUS` while the log is on |
| `replication` | Replication variables and `SHOW SLAVE STATUS`; `is_replica` stays null when the replica side cannot be asked, because "no answer" is not "not a replica" |

`-v` adds columns to the rich `all` view: descriptions and read-only flags for
configuration, units for performance metrics, and table/view counts for
databases. With `all` and `-o csv`/`-o tsv`, output falls back to JSON because
the overview is nested.

## `partition` — plans, the table lifecycle and the capability matrix

`partition` exposes the partition suggestions and the CREATE/DROP TABLE plans.
`status` prints the capability matrix (operation, probe, probe value, protocol
implemented):

```bash
python -m rhosocial.activerecord.backend.impl.mariadb partition status
```

`plan` asks for one operation and prints the decision without running DDL;
`apply` runs the chain only with `--yes`:

```bash
# CREATE side: the PARTITION BY clause a CREATE TABLE carries (a clause, not a statement)
python -m rhosocial.activerecord.backend.impl.mariadb partition plan \
  --table orders --op build --strategy 'RANGE COLUMNS' --key created_at \
  --definition p2026_01=2026-02-01 --definition p2026_02=2026-03-01

# DROP side: the whole-table plan
python -m rhosocial.activerecord.backend.impl.mariadb partition plan \
  --table orders --op table_drop
python -m rhosocial.activerecord.backend.impl.mariadb partition apply \
  --table orders --op table_drop --yes
```

`--op` names the intent from core's `PartitionOperation`, not the SQL verb;
`--requested` names properties to report (each report is honoured or refused
with a reason), and `-o json` returns the payload as one object.

Direct versus equivalent support is stated, not inferred:

- `direct_support` repeats the engine probe; it is `null` when the operation
  has no probe (`build`, `retention`, `table_drop`).
- `equivalent_support` is true when the probe says there is no direct
  statement but the chain still exists through an equivalent mechanism (a
  RANGE `split` rendered as `REORGANIZE PARTITION`, for example). The table
  output prints `note: this backend has no direct statement for the operation;
  the chain uses an equivalent mechanism`.

Exit codes for `plan`/`apply`: 0 valued (and applied with `--yes`), 1 refused,
2 no action, 3 structurally absent (no protocol), 4 usage (no strategy, or
`apply` without `--yes` -- the chain is printed, not run), 5 execution failed.

A multi-step DROP TABLE chain is non-transactional on MariaDB
(`transactional_ddl` is `False`), so it carries the
`non_transactional_chain`, `external_interference` and
`no_success_guarantee` advisories with `stop_and_report`; `apply` still runs
it. The plan fields and the CREATE/DROP ordering are in
[MariaDB Partitioning](../mariadb_specific_features/partition.md#table-lifecycle-plans-create-and-drop).

## The named commands

The five `named-*` commands are thin adapters over shared core CLI helpers. The
backend supplies the connection, output and dialect; the lookup, parameter
binding, transaction handling and rendering come from the core library, so their
meaning is the same as on any other backend:

| Command | Shared implementation |
|---------|----------------------|
| `named-expression` | `rhosocial.activerecord.backend.named_expression.cli` |
| `named-procedure` | `rhosocial.activerecord.backend.named_expression.cli_procedure` |
| `named-procedure-graph` | `rhosocial.activerecord.backend.named_expression.cli_procedure_graph` |
| `named-migration` | `rhosocial.activerecord.backend.migration.cli` |
| `named-connection` | `rhosocial.activerecord.backend.named_connection.cli` |

`named-procedure` and `named-procedure-graph` refer to Python callable classes
from the core named-expression framework, not to SQL stored procedures.

`--list` and `--describe` only read the Python definition and can run without a
server; executing the named object needs a connection.

### `named-expression`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-expression \
    myapp.queries.top_orders --database shop --param since=2026-01-01
```

Options: `-e/--example`, `--param KEY=VALUE` (repeatable), `--describe`,
`--dry-run`, `--list`, `--force` (allow DML/DDL), `--explain`, and
`--dialect-version` for capability probing when no server version is used.
`--list` takes a module; `--describe` and `--dry-run` take the expression.

### `named-procedure`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-procedure \
    myapp.procedures.monthly_report --database shop --param month=2026-03
```

Options: `--param KEY=VALUE` (repeatable), `--describe`, `--dry-run`, `--list`,
and `--transaction {auto,step,none}` (default `auto`; `step` commits each step,
`none` runs without a transaction).

### `named-procedure-graph`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-procedure-graph \
    myapp.graphs.monthly_close --database shop --params '{"month": "2026-03"}'
```

Options: `--params` (a JSON object, not repeated `--param`), `--describe`,
`--dry-run`, `--list`, `--validate`, `--waves`, `--format {json,table,text}` and
`--trace`. The graph is executed as a DAG of the procedures it names.

### `named-migration`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-migration \
    myapp.migrations.v001.CreateUsersTable --database shop --direction up
```

Options: `--direction {up,down}` (default `up`), `--record-store`
(a JSON file or a `MigrationRecordStore` FQN), `--dry-run`, `--describe`,
`--list`, `--param KEY=VALUE` (repeatable), `--all` (run all pending migrations
in a module, requires `--record-store`) and `--single-transaction` (group an
`--all` run in one transaction).

`--single-transaction` cannot make MariaDB DDL atomic: `CREATE`, `ALTER`,
`DROP` and partition maintenance commit implicitly, so it groups the run without
providing rollback. The caveat and the migration system are described in
[Migrations on MariaDB](../migration/README.md).

### `named-connection`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-connection --list myapp.connections
python -m rhosocial.activerecord.backend.impl.mariadb named-connection --show myapp.connections.prod_db
python -m rhosocial.activerecord.backend.impl.mariadb named-connection --describe myapp.connections.prod_db
```

Options: `--list`, `--show QUALIFIED_NAME`, `--describe QUALIFIED_NAME` and
`--param KEY=VALUE` (repeatable). `--list` takes the module as the positional
`qualified_name`; `--show` and `--describe` take the connection FQN as their
option value. This command opens no database connection and renders plain text,
so it takes neither the connection flags nor `-o`.

## See Also

- [Command Line: Inspecting Dialect Support](../cli.md) — the capability-surface walkthrough
- [Database introspection](../mariadb_specific_features/introspection.md) — the families behind the types
- [Connection configuration](../installation_and_configuration/configuration.md) — `MariaDBConnectionConfig`
- [SSL/TLS](../installation_and_configuration/ssl.md) — certificate material and verification
- [Migrations on MariaDB](../migration/README.md) — the migration system and its DDL caveat
