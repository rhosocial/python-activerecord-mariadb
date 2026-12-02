<!-- docs/zh_CN/README.md -->
# rhosocial-activerecord MariaDB 后端文档（中文）

本目录收录 MariaDB 后端文档的中文版本。后端文档只覆盖**本后端特有**的内容；
建模、查询、关系与通用表达式系统属于
[核心库文档](https://github.com/rhosocial/python-activerecord/tree/main/docs/en_US)。

## 目录

1. **[迁移](migration/README.md)**
   * [MariaDB 上的迁移](migration/README.md)：配置、DDL 隐式提交、版本门禁、函数式与类式两条路径
2. **[命令行 (CLI)](cli/README.md)**
   * [CLI 用法](cli/README.md)：`info`、`query`、`introspect`、`status` 与五个 `named-*` 子命令
   * [查看方言支持情况](cli.md)：`info` 的离线能力面、来由状态、`-v`/`-vv`、JSON，
     以及连接后的 `status` 与 `introspect`

## 示例

* [迁移示例](../examples/migration/README.md)

其余章节目前只有英文版本，见 [English documentation](../en_US/README.md) 与
[GitBook 风格目录](../en_US/SUMMARY.md)。
