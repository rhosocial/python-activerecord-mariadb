# 命令行界面

MariaDB 后端自带独立 CLI。安装本包会注册 `rhosocial-activerecord-mariadb`
脚本（定义在 `pyproject.toml` 的 `[project.scripts]`），模块入口与之等价：

```bash
rhosocial-activerecord-mariadb <命令> [选项]
python -m rhosocial.activerecord.backend.impl.mariadb <命令> [选项]
```

在入口或任一子命令后加 `--help` 可查看完整选项。

## 子命令

| 子命令 | 用途 | 需要连接 |
|--------|------|----------|
| `info` | 环境与能力面报告 | 可选 |
| `query` | 执行单条 SQL 并打印结果 | 需要 |
| `introspect` | 读取 catalogue 与数据类家族 | 需要 |
| `status` | 读取服务器当前配置与状态 | 需要 |
| `partition` | 分区计划、CREATE/DROP TABLE 生命周期、能力矩阵 | 需要 |
| `named-expression` | 执行 Python 中定义的命名表达式 | 视操作而定 |
| `named-procedure` | 执行 Python 中定义的命名过程 | 视操作而定 |
| `named-procedure-graph` | 执行命名过程图（DAG） | 视操作而定 |
| `named-migration` | 执行命名迁移的 UP 或 DOWN | 视操作而定 |
| `named-connection` | 列出、查看或预览命名连接 | 不需要 |

## 通用参数

下列连接与输出参数由 `query`、`introspect`、`status` 以及需要连库的命名命令
共享。`info` 接受这些连接参数，但把连接视为可选；`named-connection` 不接受
其中任何一个。

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--host` | `localhost`（环境变量 `MARIADB_HOST`） | 数据库主机 |
| `--port` | `3306`（环境变量 `MARIADB_PORT`） | 数据库端口 |
| `--database` | —（环境变量 `MARIADB_DATABASE`） | 数据库名。`introspect` 与 `status` 必需，除非给出 `--named-connection`；`query` 与 `info` 可选 |
| `--user` | `root`（环境变量 `MARIADB_USER`） | 用户名 |
| `--password` | 空（环境变量 `MARIADB_PASSWORD`） | 密码 |
| `--charset` | `utf8mb4`（环境变量 `MARIADB_CHARSET`） | 连接字符集，以 `SET NAMES` 发送 |
| `--ssl` | `auto` | `auto`、`require`、`verify-ca`、`verify-full` 或 `disabled`。`disabled` 关闭 TLS；其余值保留连接器默认的 TLS 设置。证书材料与校验开关属于 `MariaDBConnectionConfig`，不由本参数设置 |
| `--async` | 关 | 使用异步后端。`info` 接受该参数但同步生成报告，因为它不执行查询 |
| `--named-connection QUALIFIED_NAME` | — | 解析 Python 模块中保存的连接，如 `myapp.connections.prod_db` |
| `--conn-param KEY=VALUE` | — | 覆盖命名连接解析结果中的键，可重复；仅在 `--named-connection` 下生效 |
| `-o, --output` | `table` | 输出格式（见下文） |
| `--rich-ascii` | 关 | rich 表格使用 ASCII 边框而非 Unicode 边框 |

命名连接优先于显式参数：给了 `--named-connection` 就使用保存的配置（加上
`--conn-param` 覆盖）；没有它则依次使用 `--host`/`--port` 等参数和默认值。

MariaDB 只有一层命名空间并称之为 database，因此没有 `--schema`：
`--database` 既是要连的库，也是要读的库。

## 输出格式

`-o` / `--output` 选择结果的呈现方式：

| 格式 | 呈现 | 需要 `rich` |
|------|------|-------------|
| `table` | 可读表格（默认） | 需要；缺失时回落到 JSON |
| `json` | JSON 数组或对象 | 不需要 |
| `csv` | 逗号分隔值 | 不需要 |
| `tsv` | 制表符分隔值 | 不需要 |

`info` 只提供 `table` 与 `json`：csv/tsv 会把单个对象拆成两种多余的呈现。
`status all` 在指定 csv 或 tsv 时回落到 JSON，因为总览是嵌套结构而不是一张表。

`rich` 是可选依赖。装了它，`table` 渲染带边框的表格；没装则输出同一个 JSON
对象，因此没有命令会因为缺少显示依赖而失败。`--rich-ascii` 只改变边框字符。

## `info` —— 环境与能力面

`info` 构造一个 `MariaDBDialect`，不需要服务器即可作答。它报告的是框架认为
这个引擎能做什么，而不是某台服务器此刻有什么。

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info
python -m rhosocial.activerecord.backend.impl.mariadb info -v
python -m rhosocial.activerecord.backend.impl.mariadb info -vv
python -m rhosocial.activerecord.backend.impl.mariadb info -o json
```

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--version` | `10.11.0` | 未连接服务器时按此版本作答 |
| `-v` | 关 | 展开能力组（每行一个家族） |
| `-vv` | 关 | 为每个成员追加一行：答案、来由与声明它的类 |
| `-o` | `table` | `table` 或 `json` |

若给出 `--database`（或 `--named-connection`），`info` 会*尝试*连接。连接失败
时警告写到 stderr，命令仍从类给出答案：

```text
Could not connect to database for introspection: ...
Using default values for dialect information.
```

未连接时，报告描述 `--version` 指定的版本；连上之后会适配真实服务器，因此同一
问题的答案可能不同。

`json` 报告包含以下键：

| 键 | 内容 |
|----|------|
| `database` | 后端类型、版本、`version_tuple`、`connected` |
| `server` | 版本、服务器变量及其 `source`、`connected`。变量通常来自 `SHOW VARIABLES`；离线时为空并附说明 |
| `features` | 后端特有内容 |
| `capability_surface` | 组级视图：通用层与具体层、来由与差异；`member_detail` 仅在 `-vv` 时携带 |
| `capabilities` | 各 protocol 家族的支撑矩阵：`supported`、`total`、`percentage`、`origin` |
| `suggestions` | 本方言实现的 `*SuggestionSupport` protocol |
| `protocols` | `capabilities` 的兼容别名 |

`-v` 改变的是渲染出来的表格；它不改变 `-o json` 的输出，因为 JSON 里数据本来
就全在。

## `query` —— 执行 SQL

```bash
python -m rhosocial.activerecord.backend.impl.mariadb query \
    --host localhost --database shop "SELECT * FROM orders LIMIT 10"
python -m rhosocial.activerecord.backend.impl.mariadb query \
    --database shop -f query.sql
```

语句可以是位置参数 `sql`、`-f`/`--file`，或 stdin（当 stdin 不是终端时）。
每次调用执行一条语句；末尾分号允许，其余任何分号都会被拒绝（该检查不做 SQL
解析）。`query` 不要求 `--database` —— `SELECT 1` 这类不需要 schema 的语句
可以只连服务器。

专属参数：`-f FILE`、`--log-level`（默认 `INFO`）、`--rich-ascii`。连接或输出
失败时退出 `1`。

## `introspect` —— 读取 catalogue

```bash
python -m rhosocial.activerecord.backend.impl.mariadb introspect tables --database shop
python -m rhosocial.activerecord.backend.impl.mariadb introspect columns orders --database shop
python -m rhosocial.activerecord.backend.impl.mariadb introspect views user_summary --database shop
```

```text
introspect <类型> [NAME] [选项]
```

除非 `--named-connection` 提供，否则 `--database` 必需。这里没有 `--schema`：
运行只会询问它所连接的那个 database。

二十一个类型，按 `--help` 列出的顺序：

| 类型 | 读取 | `NAME` | 门禁 |
|------|------|--------|------|
| `tables` | `information_schema.TABLES` | 拒绝 | 始终回答 |
| `views` | `information_schema.VIEWS` | 可选（视图） | 始终回答 |
| `columns` | `information_schema.COLUMNS` | 必需（表） | 始终回答 |
| `indexes` | `information_schema.STATISTICS` | 必需（表） | 始终回答 |
| `foreign-keys` | `information_schema.KEY_COLUMN_USAGE` | 必需（表） | 始终回答 |
| `triggers` | `information_schema.TRIGGERS` | 可选（表） | 始终回答 |
| `database` | `information_schema.SCHEMATA`、变量 | 拒绝 | 始终回答 |
| `sequences` | `information_schema.SEQUENCES` | 可选（序列） | MariaDB 10.3+ |
| `table-options` | `information_schema.TABLES` | 可选（表） | 始终回答 |
| `partitions` | `information_schema.PARTITIONS` | 必需（表） | 始终回答 |
| `routines` | `information_schema.ROUTINES`/`PARAMETERS` | 可选（例程） | 始终回答 |
| `constraints` | `information_schema.TABLE_CONSTRAINTS`/`CHECK_CONSTRAINTS` | 必需（表） | MariaDB 10.2.1+ |
| `unused-indexes` | — | 拒绝 | 始终拒绝：MariaDB 不保存按索引计数 |
| `table-stats` | — | 拒绝 | 始终拒绝：MariaDB 不保存按表访问计数 |
| `runtime` | `performance_schema.setup_instruments` | 拒绝 | MariaDB 10.5+（performance schema） |
| `index-stats` | — | 拒绝 | 始终拒绝：MariaDB 不保存按索引使用计数 |
| `dependencies` | `information_schema.REFERENTIAL_CONSTRAINTS` | 可选（表） | 始终回答 |
| `ddl` | `SHOW CREATE TABLE`（原生） | 必需（表） | 始终回答 |
| `column-profiles` | 对表做行聚合 | 必需（表） | 始终回答 |
| `value-samples` | 对列做 `GROUP BY` | 必需（表） | 始终回答 |
| `join-coverage` | 两侧 `COUNT(DISTINCT ...)` | 拒绝 | 始终回答 |

`NAME` 在描述某张表子项的类型里是必需的（`columns`、`indexes`、
`foreign-keys`、`partitions`、`constraints`、`ddl`、`column-profiles`、
`value-samples`）；在也能针对单个成员作答的 catalogue 家族里是可选的
（`views`、`triggers`、`sequences`、`table-options`、`routines`、
`dependencies`）；在回答整个 database 的家族里被拒绝（`tables`、`database`、
`unused-indexes`、`table-stats`、`runtime`、`index-stats`、`join-coverage`）。
类型无法使用的名字会报错（退出 2），绝不会被静默忽略。

在 10.11 上，二十一个类型中有十八个作答。`sequences` 与 `constraints` 从各自
的版本下限起作答，`runtime` 从 10.5 起；`unused-indexes`、`table-stats`、
`index-stats` 在所有 MariaDB 版本都回答 `False`，连接之后以退出 2 拒绝：

```text
Error: sequences introspection is not supported by this server
```

类型专属选项：`value-samples` 的 `--column` 与 `--limit`；`join-coverage` 的
`--left-table`、`--left-column`、`--right-table`、`--right-column`。
`--include-system` 会把 MariaDB 自身的元数据库加入 `tables`。把类型专属选项
给到不读它的类型，同样会被拒绝而不是忽略。

退出码为脚本而分开：`0` 已回答，`1` 运行失败（连接、查询或缺少 `--database`），
`2` 这次请求在此处无法成立（未知类型、类型拒绝的名字、放错的选项，或服务器对
能力开关回答 `False`）。整个过程只读。

## `status` —— 当前配置与状态

```bash
python -m rhosocial.activerecord.backend.impl.mariadb status all \
    --host 127.0.0.1 --port 3306 --database shop --user root --password secret
```

除非 `--named-connection` 提供，否则 `--database` 必需。位置参数取九种之一：

| 类型 | 内容 |
|------|------|
| `all` | 完整总览（默认）：版本、会话、连接、存储、库、用户、binary log 与 replication |
| `config` | 来自 `SHOW VARIABLES` 的配置变量 |
| `performance` | 来自 `SHOW STATUS` 的状态计数 |
| `connections` | `Threads_connected` 与 `max_connections` |
| `storage` | `information_schema` 报告的数据与索引字节数（估算值，不是文件大小） |
| `databases` | 各 database 的大小、表数与视图数 |
| `users` | 用户账户 |
| `binlog` | binary log 变量，以及日志开启时的 `SHOW MASTER STATUS` |
| `replication` | replication 变量与 `SHOW SLAVE STATUS`；无法询问副本侧时 `is_replica` 保持 null，因为"没有答案"不等于"不是副本" |

`-v` 为 rich 的 `all` 视图追加列：配置项的说明与只读标记、性能指标的计量单位、
database 的表/视图计数。`all` 配 `-o csv`/`-o tsv` 时回落到 JSON，因为总览是
嵌套结构。

## `partition` —— 计划、表生命周期与能力矩阵

`partition` 暴露分区建议与 CREATE/DROP TABLE 计划。`status` 打印能力矩阵
（操作、探针、探针值、协议是否实现）：

```bash
python -m rhosocial.activerecord.backend.impl.mariadb partition status
```

`plan` 只询问一个操作并打印决策，不执行 DDL；`apply` 只有带 `--yes` 才执行语句链：

```bash
# CREATE 侧：CREATE TABLE 将携带的 PARTITION BY 子句（是子句，不是语句）
python -m rhosocial.activerecord.backend.impl.mariadb partition plan \
  --table orders --op build --strategy 'RANGE COLUMNS' --key created_at \
  --definition p2026_01=2026-02-01 --definition p2026_02=2026-03-01

# DROP 侧：整表计划
python -m rhosocial.activerecord.backend.impl.mariadb partition plan \
  --table orders --op table_drop
python -m rhosocial.activerecord.backend.impl.mariadb partition apply \
  --table orders --op table_drop --yes
```

`--op` 命名的是核心库 `PartitionOperation` 中的意图，而不是 SQL 动词；
`--requested` 指定要报告的属性（每份报告要么已兑现、要么被拒绝并给出原因），
`-o json` 以单个对象返回内容。

直接支持与等价支持会被明确写出，而不是靠推断：

- `direct_support` 重复引擎探针的结果；操作本身没有探针时（`build`、`retention`、
  `table_drop`）为 `null`。
- `equivalent_support` 在“探针说没有直接语句、但语句链通过等价机制仍然存在”时为
  真（例如以 `REORGANIZE PARTITION` 渲染的 RANGE `split`）。表格输出会打印
  `note: this backend has no direct statement for the operation; the chain uses an equivalent mechanism`。

`plan`/`apply` 的退出码：0 有值（带 `--yes` 时已执行），1 被拒绝，2 无需操作，
3 结构上不存在（无协议），4 用法问题（缺少策略，或 `apply` 未带 `--yes`——只打印
不执行），5 执行失败。

在 MariaDB 上多步 DROP TABLE 语句链是非事务性的（`transactional_ddl` 为 `False`），
因此会携带 `non_transactional_chain`、`external_interference` 与
`no_success_guarantee` 警告并报告 `stop_and_report`；`apply` 仍会执行它。计划字段
与 CREATE/DROP 次序见
[MariaDB 分区](../../en_US/mariadb_specific_features/partition.md)（该页目前只有英文版）。

## 五个命名命令

五个 `named-*` 子命令都是共享核心 CLI 辅助模块的薄适配层。后端提供连接、输出与
方言；查找、参数绑定、事务处理与渲染来自核心库，因此它们的语义与其他后端一致：

| 子命令 | 共享实现 |
|--------|----------|
| `named-expression` | `rhosocial.activerecord.backend.named_expression.cli` |
| `named-procedure` | `rhosocial.activerecord.backend.named_expression.cli_procedure` |
| `named-procedure-graph` | `rhosocial.activerecord.backend.named_expression.cli_procedure_graph` |
| `named-migration` | `rhosocial.activerecord.backend.migration.cli` |
| `named-connection` | `rhosocial.activerecord.backend.named_connection.cli` |

`named-procedure` 与 `named-procedure-graph` 指核心 named-expression 框架中的
Python 可调用类，**不是** SQL 存储过程。

`--list` 与 `--describe` 只读取 Python 定义，无需服务器即可运行；真正执行命名
对象才需要连接。

### `named-expression`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-expression \
    myapp.queries.top_orders --database shop --param since=2026-01-01
```

选项：`-e/--example`、`--param KEY=VALUE`（可重复）、`--describe`、
`--dry-run`、`--list`、`--force`（允许 DML/DDL）、`--explain`，以及在不使用
服务器版本时用于能力探测的 `--dialect-version`。`--list` 接收模块；
`--describe` 与 `--dry-run` 接收表达式。

### `named-procedure`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-procedure \
    myapp.procedures.monthly_report --database shop --param month=2026-03
```

选项：`--param KEY=VALUE`（可重复）、`--describe`、`--dry-run`、`--list`，以及
`--transaction {auto,step,none}`（默认 `auto`；`step` 每步提交，`none` 不开事务）。

### `named-procedure-graph`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-procedure-graph \
    myapp.graphs.monthly_close --database shop --params '{"month": "2026-03"}'
```

选项：`--params`（JSON 对象，不是重复的 `--param`）、`--describe`、
`--dry-run`、`--list`、`--validate`、`--waves`、`--format {json,table,text}` 与
`--trace`。图按其命名的过程以 DAG 方式执行。

### `named-migration`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-migration \
    myapp.migrations.v001.CreateUsersTable --database shop --direction up
```

选项：`--direction {up,down}`（默认 `up`）、`--record-store`（JSON 文件或
`MigrationRecordStore` 的限定名）、`--dry-run`、`--describe`、`--list`、
`--param KEY=VALUE`（可重复）、`--all`（按依赖顺序运行模块内全部待执行迁移，
需要 `--record-store`）与 `--single-transaction`（把一次 `--all` 运行编组到
一个事务）。

`--single-transaction` 无法让 MariaDB 的 DDL 原子化：`CREATE`、`ALTER`、`DROP`
与分区维护会隐式提交，因此它只是编组这次运行，并不提供回滚。该注意事项与迁移
系统见 [MariaDB 上的迁移](../migration/README.md)。

### `named-connection`

```bash
python -m rhosocial.activerecord.backend.impl.mariadb named-connection --list myapp.connections
python -m rhosocial.activerecord.backend.impl.mariadb named-connection --show myapp.connections.prod_db
python -m rhosocial.activerecord.backend.impl.mariadb named-connection --describe myapp.connections.prod_db
```

选项：`--list`、`--show QUALIFIED_NAME`、`--describe QUALIFIED_NAME` 与
`--param KEY=VALUE`（可重复）。`--list` 通过位置参数 `qualified_name` 接收模块；
`--show` 与 `--describe` 通过各自的选项值接收连接限定名。本命令不打开数据库
连接，输出纯文本，因此既不接受连接参数，也不接受 `-o`。

## 相关文档

- [命令行：查看方言支持情况](../cli.md) —— 能力面走读
- [内省](../../en_US/mariadb_specific_features/introspection.md) —— 类型背后的家族（该页目前只有英文版）
- [连接配置](../../en_US/installation_and_configuration/configuration.md) —— `MariaDBConnectionConfig`（该页目前只有英文版）
- [SSL/TLS](../../en_US/installation_and_configuration/ssl.md) —— 证书材料与校验（该页目前只有英文版）
- [MariaDB 上的迁移](../migration/README.md) —— 迁移系统与 DDL 注意事项
