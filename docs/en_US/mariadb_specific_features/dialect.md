<!-- docs/en_US/mariadb_specific_features/dialect.md -->
# MariaDB dialect

The dialect binds core expression objects to MariaDB SQL. It is the single
place where rendering decisions — quoting, literal formatting, clause order and
version-sensitive spelling — are made.

## Identifiers and quoting

MariaDB identifiers are quoted with backticks. Reserved words are escaped
against a version-aware list maintained in the backend (`reserved_words.py`),
so a column named `order` or `status` is rendered safely:

```sql
SELECT `users`.`name` FROM `users` WHERE `users`.`status` = %s
```

Placeholders are the `mariadb` connector's `%s` form; values travel as a
separate parameter tuple, never interpolated into the SQL text.

## AUTO_INCREMENT and RETURNING

`AUTO_INCREMENT` is rendered on integer primary-key columns. To retrieve a
database-generated key:

- use the backend's `RETURNING` support (MariaDB 10.5+) where applicable, or
- read `QueryResult.last_insert_id`, which is backed by `LAST_INSERT_ID()`.

`RETURNING` for `UPDATE` is a later addition (13.0) and is gated separately from
INSERT/DELETE/REPLACE.

The dialect's `suggest_dml_returning` mirrors this split:

- MariaDB 10.5+ INSERT/REPLACE → `RETURNING`; a bulk write is `PER_ROW`, so every
  inserted row can be handed back.
- Older versions → `LAST_INSERT_ID` only for a single, integer,
  database-generated key. Bulk is `FIRST_OF_BATCH`: only the first id is
  reliable, and `first + j` is a contiguous-id assumption rather than a
  guarantee.
- With any other key shape, a natural or caller-supplied key gives `FOLLOW_UP`
  (same-session read after the write); otherwise the answer is `NONE`.

The answer is operation-aware, because a row is not observable at the same
moment for every statement:

- `INSERT` and `UPDATE` read back **after** the write: an INSERT by the key it
  has just been given (`PRIMARY_KEY` for a caller-supplied key, `NATURAL_KEY`
  for a declared natural key), an UPDATE by the predicate that selected the row
  (`WRITE_PREDICATE`), so the `consistency` is `SAME_SESSION`.
- `DELETE` reads back **before** the write: once the row is deleted no later
  read can find it, so the plan carries `BEFORE_WRITE` and demands
  `SAME_TRANSACTION`.
- The follow-up is always a single-row `FollowUpReadPlan` (`scope=SINGLE`); a
  batch runs it once per row. It is attached only when the mechanism is
  `FOLLOW_UP` — a `RETURNING`, `LAST_INSERT_ID` or `NONE` answer never carries
  one.

The version gates stay separate per operation: `INSERT`/`DELETE` `RETURNING`
arrives at 10.5, `UPDATE RETURNING` only at 13.0 (single-table UPDATE), so a
pre-13.0 server answers an UPDATE with `FOLLOW_UP` even while it happily
returns INSERT rows.

See the core
[DML write-back](https://github.com/rhosocial/python-activerecord/blob/main/docs/en_US/backend/dml_returning.md)
chapter for the full decision flow.

## DDL spelling

The backend owns the MariaDB side of DDL: `ENGINE`, `CHARSET`, `COLLATE`,
`AUTO_INCREMENT`, `WITH SYSTEM VERSIONING`, index definitions and table
options. A column that says `NOT NULL` in the portable declaration stays
`NOT NULL`; optional columns remain nullable. See
[DDL Operations](../ddl/README.md).

## MariaDB-only expressions

Everything beyond portable SQL lives under
`rhosocial.activerecord.backend.impl.mariadb.expression`:

- `partition` — partition and subpartition DDL
- `json`, `json_table` — JSON path access and JSON_TABLE
- `spatial`, `match_against`, `set_type` — spatial predicates, full-text and SET operations
- `routine`, `admin`, `maintenance`, `show`, `status` — MariaDB administrative and introspection statements
- `table_options`, `alter_table`, `column` — engine/charset and column attributes

No hand-written SQL string is needed to use these; construct the expression and
call `.to_sql()` to preview it.

## Preview before executing

```python
sql, params = User.query().where(User.c.age >= 18).to_sql()
print(sql, params)
```

Only an explicit execution step sends the statement to the server, so every
piece of generated SQL can be inspected first.

## Version awareness

The dialect asks the connected server for its version and resolves feature gates
before emitting newer syntax. See [Version gates](version_gates.md) and
[Supported versions](../introduction/supported_versions.md).
