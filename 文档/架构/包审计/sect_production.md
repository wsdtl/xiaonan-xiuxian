# core/sect_production

## 身份

- 包：`plugins/xiuxian/game/core/sect_production`
- owner：宗门灵脉/灵田资源生产、地形选择/清除、收取
- 公开面：SectProductionError、SectProductionFacility、SectProductionOutput、SectProductionResult、SectProductionService、SectProductionStatus、SectProductionView

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载生产规则/设施 | 规则错误 |
| `view(id)` | 人物 | 地形/产出视图 | SectProductionError |
| `select_terrain/clear_terrain` | 地形 | 生产设施变更 | SectProductionError |
| `collect(id, request)` | 收取命令 | 产出结算/回执 | SectProductionError |
| `replay` | 请求 | 已提交结果 | Conflict |

## 错误出口

- SectProductionError 表示未入宗、地形不合法、无产出或并发。
- 生产写入只在本核心事务内完成；页面只读。

## 调用方向

- 允许：core 宗门分支、features、cmd、web 从包顶层使用。
- 禁止：sect_production 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由宗门灵田命令和页面调用。
- 判据：资源生产事务、宗门页面。
