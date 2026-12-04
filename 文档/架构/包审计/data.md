# core/data

## 身份

- 包：`plugins/xiuxian/game/core/data`
- owner：正式 JSON 唯一快照、读取规则、实体/资源池索引、Schema 与字段校验
- 公开面：`ContractSet`、`DefinitionSchemaValidator`、`JsonDataError`、`JsonDataService`、`JsonDataStatus`、`JsonEntity`、`JsonValue`、`NumberPrefix`、`SchemaError`、`SchemaValidator`、`base_resource_names`、`boolean`、`bounded_number`、`clean_number`、`five_elements`、`freeze_json`、`materialize`、`nonempty_text`、`nonnegative_int`、`number`、`number_prefixes`、`positive_int`、`positive_number`、`ratio`、`require_mapping`、`resource_cap_attribute`、`resource_cap_attributes`、`resource_caps`、`resource_definitions`、`round_resource`、`sequence`、`speech`、`strict_text`

## 公开函数

| 函数/方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 读取并冻结正式 JSON | `JsonDataError`、`SchemaError` |
| `status()` | 无 | `JsonDataStatus` | 无 |
| `dataset(name)` | 数据集名 | 只读映射 | 缺数据集 |
| `entity/entities/entity_record` | 类别/编号 | 实体只读视图 | 缺实体 |
| `entity_fields/pool_fields` | 字段选择 | 字段子集 | 字段错误 |
| `pool_members/pools/resource_*` | 资源池 | 成员/上限/定义 | 缺池 |
| `freeze_json/materialize` | JSON 值 | 冻结/物化副本 | 类型错误 |
| `playable_category` | 实体类别 | 当前玩法类别 | 无 |
| 字段函数 | 原始值 | 校验后的标量/容器 | `JsonDataError`/类型错误 |

## 错误出口

- `JsonDataError` 是数据/字段错误；`SchemaError` 是结构校验错误。
- 调用方提交稳定编号和读取请求；不遍历数据目录、不补默认值。
- 数据服务不解释玩法语义，不写数据库。

## 调用方向

- 允许：core、features、组合根从包顶层读取数据服务与字段函数。
- 禁止：data 反向 import features/cmd/web/database。
- 正式 JSON 是唯一数据源；测试输入放 tests，不塞进正式数据。

## 出口与测试

- 无 HTTP/命令出口；由组合根加载、领域服务读取。
- 判据：契约形状、正式库保护、数据加载与字段校验、发布包。
