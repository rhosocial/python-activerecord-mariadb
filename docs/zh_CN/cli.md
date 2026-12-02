<!-- docs/zh_CN/cli.md -->
# 命令行：查看方言支持情况

MariaDB 后端自带一个 CLI，用于在不写代码的情况下查看"这个方言答什么、与共有词汇
差在哪"，以及在连上服务器之后读取真实的库结构。

```bash
python -m rhosocial.activerecord.backend.impl.mariadb --help
```

子命令：`info`、`query`、`introspect`、`status`、`named-expression`、
`named-procedure`、`named-procedure-graph`、`named-migration`、
`named-connection`。

## `info`：不需要数据库

`info` 只构造方言类，不连接任何服务器：

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info
python -m rhosocial.activerecord.backend.impl.mariadb info -v
python -m rhosocial.activerecord.backend.impl.mariadb info -vv
python -m rhosocial.activerecord.backend.impl.mariadb info -o json
```

这是判断"框架认为这个引擎能做什么"的入口。它回答的是**能力面**，不是
"服务器此刻有什么"。

若传了 `--database`，它会*尝试*连接；连接失败时警告写到 stderr，命令仍然从类
给出答案：

```text
Could not connect to database for introspection: Failed to connect: ...
Using default values for dialect information.
```

未连接时，它回答的是 `--version` 指定的版本；不指定则为 10.11.0。想看看换一个
版本后能力面如何变化，显式指定即可：

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info --version 10.5.0
```

总数不随版本变化——词汇是同一套——但答案会变。10.2 下 `mariadb:sequence`
是 `yes=9 no=6`，10.5 下是 `yes=13 no=2`；`mariadb:returning` 则从
`yes=0 no=9` 变成 `yes=7 no=2`。

### 读输出

默认版本 10.11.0 下，末尾会多出一节：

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

四个数字是**来由**，不是开关值：

| 词 | 含义 |
|---|---|
| `reuse` | 通用层的实现在生效 |
| `override` | 本后端替换了通用层的 |
| `proprietary` | 通用层从未声明的词汇，本引擎自有 |
| `absent` | 无人声明 |

开关另有一行统计：`yes=… no=…`。若出现 `unresolved=…`，表示那个探针抛了异常——
通常是服务器版本或编译期扩展不足，**不是**"拒绝"。本方言的版本门禁直接回答
`False` 而不抛异常，因此在 10.2、10.5、10.11、11.4 的离线运行里都没有出现
`unresolved`；这个状态本身仍然存在：探针真抛异常时要读成"这台服务器问不出来"，
而不是"不行"。

同一个组名可以同时出现在两层。这里的 `cte` 就列了两次：通用层那一条声明了它自己
回答的三个成员，而 `mariadb:cte` 声明的是**另外**三个成员
（`supports_basic_cte`、`supports_materialized_cte`、`supports_recursive_cte`）——
同名的具体组是在补充词汇，不一定是在改写通用层的成员。

`-v` 会在末尾展开"差异清单"：本后端自有词汇的每一个组，逐成员列出
（10.11.0 下为 41 个组、557 个成员）。它们全部带 `mariadb:` 前缀；本后端复用的
通用组不会在这里重复。

### `-vv`：诊断视图

`-vv` 会为每个成员追加一行，给出**答案、来由、以及生效声明的类**：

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

`<-` 右边那一列最值得看：

- 提供者是某个**域 mixin** → 正常，答案属于它所在的域。
- 提供者是**方言类自身** → 答案写在了组合骨架上，而那里不是能力域；这通常意味着
  某个组会从解析面上消失。本方言里 34 个这样的成员全部落在 `mariadb:dialect`，
  也就是那个描述组合本身的组。
- 开关显示 `unresolved(…)` → 依赖服务器状态，不可当作拒绝。
- 格式化器与校验器显示 `-` 而不是 `True`/`False`：它们没有是/否答案，只有声明。
  1079 个成员中，463 个是开关，417 个是格式化器，199 个是校验器。

### `-o json`

JSON 里同一个结构位于 `capability_surface` 键下，含 `target`、`dialect_class`、
`groups`、`generic_groups`、`specific_groups`、`differences`、`totals`。这里的
差异清单始终是完整的"组 → 成员"映射，所以 `-v` 对 JSON **没有影响**：
`info -o json` 与 `info -v -o json` 实测逐字节相同（10.11.0 下为 66,453 字节）。

成员的逐项细节**默认不携带**——它按成员重复一个全限定类名，会占掉绝大部分体积；
只有 `-vv` 时才带上，此时每个组多一个 `member_detail` 对象，同一条命令涨到
477,126 字节（约为默认的七倍）：

```bash
python -m rhosocial.activerecord.backend.impl.mariadb info -vv -o json \
  | jq '.capability_surface.groups["mariadb:types"].member_detail
        | to_entries[0]'
```

`-v` 的展开只是*渲染*层面的选择；在 JSON 里数据本来就全在。

## `rich` 是可选依赖

装了就渲染成表格与彩色排版；没装则同一命令输出 JSON。两者都是正常结果，不是降级
错误：

```bash
pip install rich          # 想要表格
```

`info` 只提供 `table` 与 `json`（csv/tsv 会把单个对象拆成两种多余的呈现）。`rich`
缺席时 `table` 回落到同一个 JSON 对象，因此 `info` 不会因为缺一个显示依赖而失败。

程序化调用时不要依赖输出格式，用 `-o json` 明确请求。

## 连上服务器之后：`status` 与 `introspect`

`info` 说的是**方言类**的答案；要判断**这台服务器**的真实情况，需要先连接。所有
需要连接的子命令都接受同一组参数：`--host`、`--port`、`--database`、`--user`、
`--password`、`--charset`、`--ssl {auto,require,verify-ca,verify-full,disabled}`、
`--async`、`--named-connection`、可重复的 `--conn-param KEY=VALUE`，以及
`MARIADB_*` 环境变量。MariaDB 只有一层命名空间，所以没有 `--schema`：
`--database` 既是要连的库，也是要读的库。

### `status`：服务器此刻的配置与状态

```bash
python -m rhosocial.activerecord.backend.impl.mariadb status all --database app \
  --host 127.0.0.1 --port 3306 --user root --password secret
```

`status` 取 `all`（默认）、`config`、`performance`、`connections`、`storage`、
`databases`、`users`、`binlog`、`replication` 之一——返回活值（版本、变量、状态
计数），与 `info` 的静态答案互补。`all` 配 `-o csv`/`-o tsv` 时会回落到 JSON，
因为总览是嵌套结构而不是一张表。

### `introspect`：库结构

```bash
python -m rhosocial.activerecord.backend.impl.mariadb introspect tables -o json \
  --database app
python -m rhosocial.activerecord.backend.impl.mariadb introspect columns orders -o json \
  --database app
python -m rhosocial.activerecord.backend.impl.mariadb introspect indexes orders -o json \
  --database app
```

这一步读的是 catalogue：真实存在哪些表、列、索引、约束、视图、序列、例程。它与
能力面是两个不同的问题——能力面说"我能渲染什么语句"，内省说"库里实际有什么"。
可查的族有 `tables`、`views`、`columns`、`indexes`、`foreign-keys`、`triggers`、
`database`、`sequences`、`table-options`、`partitions`、`routines`、`constraints`、
`unused-indexes`、`table-stats`、`runtime`、`index-stats`、`dependencies`、`ddl`、
`column-profiles`、`value-samples`、`join-coverage`；`NAME` 对其中一些是必需的
（`columns`、`indexes`、`foreign-keys`、`partitions`、`constraints`、`ddl`、
`column-profiles`、`value-samples`），对另一些是可选的，而在它无法收窄答案的族
（`tables`、`database`）会被拒绝。

受版本或引擎限制的族在连接之后由对应探针拒绝，退出码 **2**，并给出
`Error: sequences introspection is not supported by this server` 一类的消息——
问题在这里是成立的，缺答案的是服务器：

- `sequences`——MariaDB 10.3 起；
- `runtime`——performance schema，10.5 起；
- `unused-indexes`、`table-stats`、`index-stats`——MariaDB 不保存按索引或按表的
  使用计数，任何版本都回答 `False`。

退出码为脚本而分开：`0` 已回答，`1` 运行失败（连接或查询），`2` 这次请求在此处
无法成立。

### 版本会改变答案

连接也是让答案变成**这台服务器**的答案的步骤。`MariaDBBackend.connect()` 会调用
`introspect_and_adapt()`，CLI 另外再显式调用一次。它重新读取服务器版本、用它重建
方言、按版本重新推导保留字集合（12.3 起 `conversion`/`to_date`，13.1 起 `deny`），
并记录方言作答所依赖的会话变量——`SHOW SESSION VARIABLES`，外加不带作用域读取的
`explicit_defaults_for_timestamp`。此后 `supports_*()` 的回答才反映**这台服务器**，
而不是类上的默认值：

- 在 `info` 里答的是"类能做什么"，针对它被告知的版本（未指定时是 10.11.0）；
- 在连接并适配之后，同一个问题的答案可能不同。

要判断一个版本相关的特性到底能不能用，正确顺序是：连接、适配、再问。

```bash
python -m rhosocial.activerecord.backend.impl.mariadb status config --database app
python -m rhosocial.activerecord.backend.impl.mariadb info -vv --database app
```

带 `--database` 的 `info` 会连接、适配，并把服务器版本印在能力面旁边——`info`
并不局限于离线答案。若某探针在未连接时显示 `unresolved(…)`，连上并适配之后再问
通常会得到明确的是/否。

## 与代码里调用同一份实现

CLI 与程序用的是同一套内核：

```python
from rhosocial.activerecord.backend.dialect import describe_dialect
from rhosocial.activerecord.backend.impl.mariadb.dialect import MariaDBDialect

surface = describe_dialect(MariaDBDialect())                              # 摘要
detailed = describe_dialect(MariaDBDialect(), include_member_detail=True)  # 诊断视图
```

要问哪个版本就传哪个版本；不带版本的 `MariaDBDialect()` 必须由后端适配之后，才能
使用依赖版本的答案：

```python
surface = describe_dialect(MariaDBDialect(version=(10, 11, 0)))
```

未适配的实例同样能给出一份能力面，但它的版本门禁按保守值作答：裸
`MariaDBDialect()` 上 `mariadb:returning` 是 `yes=0 no=9`，10.11.0 下是
`yes=7 no=2`。

`describe_dialect` 只需要方言类，不需要连接——这与 `info` 离线可用的原因是同一个。

## 相关文档

- **[CLI 用法](cli/README.md)** —— 全部子命令与参数
- **[方言](../en_US/mariadb_specific_features/dialect.md)** —— MariaDB 方言自身的
  实现与差异（该页目前只有英文版）
- **[内省](../en_US/mariadb_specific_features/introspection.md)** —— 后端提供的
  内省能力（该页目前只有英文版）
- **[通用层与具体层](https://github.com/Rhosocial/python-activerecord/blob/main/docs/zh_CN/backend/capability-surface.md)** —— 能力组、来由
  状态与组合策略
