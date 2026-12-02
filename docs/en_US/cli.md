<!-- docs/en_US/cli.md -->
# Command Line: Inspecting Dialect Support

The MariaDB backend ships a CLI for answering, without writing code, what this
dialect answers and where it differs from the shared vocabulary — and, once
connected, what the server's own catalogue actually holds.

```bash
python -m rhosocial.activerecord.backend.impl.mariadb --help
```

Subcommands: `info`, `query`, `introspect`, `status`, `named-expression`,
`named-procedure`, `named-procedure-graph`, `named-migration`,
`named-connection`.

## `info`: no database needed

`info` builds the dialect class and connects to nothing:

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info
python -m rhosocial.activerecord.backend.impl.mariadb info -v
python -m rhosocial.activerecord.backend.impl.mariadb info -vv
python -m rhosocial.activerecord.backend.impl.mariadb info -o json
```

This is the entry point for "what does the framework believe this engine can
do". It answers the **capability surface**, not "what the server currently has".

If a `--database` is passed it *tries* to connect. When that fails the warning
goes to stderr and the command still answers from the class:

```text
Could not connect to database for introspection: Failed to connect: ...
Using default values for dialect information.
```

Without a connection, the version it answers for is the one named on
`--version`, or 10.11.0 when omitted. Ask for another release to see how the
surface moves:

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info --version 10.5.0
```

The totals do not move with the version — the vocabulary is the same — but the
answers do. At 10.2 `mariadb:sequence` reads `yes=9 no=6`; at 10.5 it reads
`yes=13 no=2`, and `mariadb:returning` goes from `yes=0 no=9` to
`yes=7 no=2`.

### Reading the output

The command ends with a section like this (measured at the default 10.11.0):

```text
Capability Groups (support degree):
  91 groups (50 generic, 41 specific); 1079 members: 522 reuse, 237 override, 320 proprietary; 557 answers differ from the shared vocabulary

  Shared vocabulary (generic layer)
    cte                                   3 members  (3 reuse)  yes=1 no=0
    ddl_table                            39 members  (39 reuse)  yes=8 no=9
    ...
  This backend's own vocabulary (specific layer)
    types                               113 members  (113 proprietary)  yes=56 no=5
    partition                            47 members  (8 override, 39 proprietary)  yes=26 no=4
    ...
```

The four counts are **provenance**, not switch values:

| Word | Means |
|------|-------|
| `reuse` | generic's implementation is in force |
| `override` | this backend replaced generic's |
| `proprietary` | vocabulary generic never declared — this engine's own |
| `absent` | nothing declares it |

Switches get their own tally, `yes=… no=…`. An `unresolved=…` entry means that
probe raised — usually an insufficient server version or a missing compile-time
extension, and **not** a refusal. This dialect's version gates answer `False`
rather than raise, so no `unresolved` entry appeared offline at 10.2, 10.5,
10.11 or 11.4; the state still exists for a probe that does raise, and must then
be read as "this server could not be asked", never as "no".

A group name can appear in both layers. Here `cte` is listed twice: the generic
entry declares three members it answers itself, while `mariadb:cte` declares
three *different* members (`supports_basic_cte`, `supports_materialized_cte`,
`supports_recursive_cte`) — a specific group of the same name adds vocabulary,
it does not necessarily rewrite the generic members.

`-v` appends the difference list: every group in this backend's own vocabulary,
member by member (41 groups, 557 members at 10.11.0). All of them are
`mariadb:`-qualified; the generic groups this backend reuses are not repeated.

### `-vv`: the diagnostic view

`-vv` adds a line per member with the **answer, the provenance, and the class
whose declaration is in force**:

```text
    cte                                   3 members  (3 reuse)  yes=1 no=0
        supports_unconditional_cte_order_by      True         reuse      <- CTEMixin
    ...
    cte                                   3 members  (3 override)  yes=0 no=3
        supports_basic_cte                       False        override   <- MariaDBCTEMixin
    fulltext_search                       4 members  (3 override, 1 proprietary)  yes=3 no=0
        format_match_against_expression          -            proprietary <- MariaDBFullTextSearchMixin
        supports_fulltext_index                  True         override   <- MariaDBFullTextSearchMixin
        supports_fulltext_parser                 True         override   <- MariaDBFullTextSearchMixin
        supports_fulltext_query_expansion        True         override   <- MariaDBFullTextSearchMixin
```

The column after `<-` is the one worth reading:

- provider is a **domain mixin** → normal; the answer belongs to the domain it is about.
- provider is the **dialect class itself** → the answer was written in the
  composition skeleton, which is not a capability domain; a group usually
  disappears from the resolved surface when that happens. In this dialect all 34
  such members sit in `mariadb:dialect`, the group that names the composition
  itself.
- a switch shows `unresolved(…)` → it depends on the server, and must not be read
  as a refusal.
- a formatter or validator shows `-` instead of `True`/`False`: it has no
  yes/no answer, only a declaration. Of the 1,079 members, 463 are switches,
  417 formatters and 199 validators.

### `-o json`

The same structure appears under the `capability_surface` key: `target`,
`dialect_class`, `groups`, `generic_groups`, `specific_groups`, `differences`,
`totals`. The difference list is always the full group→member map here, so `-v`
does **not** change the JSON: `info -o json` and `info -v -o json` were
byte-identical (66,453 bytes at 10.11.0).

Per-member detail is **not** carried by default — it repeats a fully-qualified
class name per member and dominates the payload — and is present only at `-vv`,
where every group gains a `member_detail` object and the same command grows to
477,126 bytes (about seven times the default):

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info -vv -o json \
  | jq '.capability_surface.groups["mariadb:types"].member_detail
        | to_entries[0]'
```

`-v`'s expansion is a *rendering* choice; in JSON the data is already there.

## `rich` is optional

With it installed the same command renders a table; without it, JSON. Both are
correct outcomes rather than a degradation:

```bash
pip install rich          # if you want the table
```

`info` offers only `table` and `json` (csv/tsv would advertise two renderings
of a single object). With `rich` absent, `table` falls back to the same JSON
object, so `info` never fails for a missing display dependency.

When calling the CLI from a script, do not depend on the format — ask with
`-o json`.

## After connecting: `status` and `introspect`

`info` reports what the **dialect class** answers. To learn what **this server**
does, connect first. Every connection-taking subcommand accepts the same flags:
`--host`, `--port`, `--database`, `--user`, `--password`, `--charset`,
`--ssl {auto,require,verify-ca,verify-full,disabled}`, `--async`,
`--named-connection`, repeated `--conn-param KEY=VALUE`, plus the `MARIADB_*`
environment variables. MariaDB has one namespace level, so there is no
`--schema`: `--database` is both the database to connect to and the one to read.

### `status`: the server's live configuration and state

```bash
python -m rhosocial.activerecord.backend.impl.mariadb status all --database app \
  --host 127.0.0.1 --port 3306 --user root --password secret
```

`status` takes one of `all` (default), `config`, `performance`, `connections`,
`storage`, `databases`, `users`, `binlog`, `replication` — live values such as
the version, variables and status counters, complementing `info`'s static
answers. With `all` and `-o csv`/`-o tsv` the output falls back to JSON, because
the overview is nested rather than tabular.

### `introspect`: the catalogue

```bash
python -m rhosocial.activerecord.backend.impl.mariadb introspect tables -o json \
  --database app
python -m rhosocial.activerecord.backend.impl.mariadb introspect columns orders -o json \
  --database app
python -m rhosocial.activerecord.backend.impl.mariadb introspect indexes orders -o json \
  --database app
```

This reads the catalogue: which tables, columns, indexes, constraints, views,
sequences and routines really exist. It is a different question from the
capability surface — the surface says "which statements can I render",
introspection says "what the database actually holds". The families are `tables`,
`views`, `columns`, `indexes`, `foreign-keys`, `triggers`, `database`,
`sequences`, `table-options`, `partitions`, `routines`, `constraints`,
`unused-indexes`, `table-stats`, `runtime`, `index-stats`, `dependencies`,
`ddl`, `column-profiles`, `value-samples`, `join-coverage`; a `NAME` is required
for some (`columns`, `indexes`, `foreign-keys`, `partitions`, `constraints`,
`ddl`, `column-profiles`, `value-samples`), optional for others, and refused
where it cannot narrow the answer (`tables`, `database`).

Version- and engine-gated families are refused after connecting, by the probe
that answers for them, with exit code **2** and a message such as
`Error: sequences introspection is not supported by this server` — the question
is valid here, the server is what lacks the answer:

- `sequences` — MariaDB 10.3 and later;
- `runtime` — the performance schema, 10.5 and later;
- `unused-indexes`, `table-stats`, `index-stats` — MariaDB keeps no per-index or
  per-table use counters, so these answer `False` on every version.

Exit codes are split for scripts: `0` answered, `1` the run failed (connection
or query), `2` the request cannot be served here.

### The version changes the answers

Connecting is also what makes the answers *this server's*.
`MariaDBBackend.connect()` calls `introspect_and_adapt()`, and the CLI calls it
explicitly as well. It re-reads the server version, rebuilds the dialect with it,
re-derives the reserved-word set the version requires (`conversion`/`to_date`
from 12.3, `deny` from 13.1), and records the session variables the dialect
answers from — `SHOW SESSION VARIABLES`, plus `explicit_defaults_for_timestamp`
read without a scope. Only then does `supports_*()` reflect **that server**
rather than the class's defaults:

- answers "what the class can do" in `info`, for the version it was given
  (10.11.0 when none was);
- may answer differently for the same question once connected and adapted.

To decide whether a version-gated feature is usable, the order matters: connect,
adapt, then ask.

```bash
python -m rhosocial.activerecord.backend.impl.mariadb status config --database app
python -m rhosocial.activerecord.backend.impl.mariadb info -vv --database app
```

`info` with `--database` connects, adapts, and prints the server's version next
to the surface — `info` is not restricted to the offline answer. A probe that
reads `unresolved(…)` offline becomes a definite yes or no once connected and
adapted.

## The same implementation, from code

The CLI and your code use one kernel:

```python
from rhosocial.activerecord.backend.dialect import describe_dialect
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

surface = describe_dialect(MariaDBDialect())                              # summary
detailed = describe_dialect(MariaDBDialect(), include_member_detail=True)  # diagnostic
```

Pass the version you mean to ask about; `MariaDBDialect()` without one must be
adapted by a backend before version-dependent answers are used:

```python
surface = describe_dialect(MariaDBDialect(version=(10, 11, 0)))
```

An unadapted instance still yields a surface, but its version gates answer
conservatively: `mariadb:returning` reads `yes=0 no=9` on a bare
`MariaDBDialect()`, against `yes=7 no=2` at 10.11.0.

`describe_dialect` needs only the dialect class, never a connection — the same
reason `info` works offline.

## See also

- **[CLI usage](cli/README.md)** — every subcommand and its options
- **[Dialect](mariadb_specific_features/dialect.md)** — this backend's own implementation
- **[Introspection](mariadb_specific_features/introspection.md)** — the capabilities it exposes
- **[The Generic and Specific Layers](https://github.com/Rhosocial/python-activerecord/blob/main/docs/en_US/backend/capability-surface.md)** — groups,
  provenance states and composition strategies
