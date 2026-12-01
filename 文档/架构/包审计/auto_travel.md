# core/auto_travel

## 身份

- 包：`plugins/xiuxian/game/core/auto_travel`
- owner：无功能地点闭关/探险前的自动寻路
- 公开面：AutoTravelError、AutoTravelService

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `ensure_at_function(...)` | 人物/功能/目的地 | 位置变更计划或已到达 | AutoTravelError |

## 错误出口

- AutoTravelError 表示无可达路线/功能不匹配。
- 只生成位置计划，不直接写数据库；调用方组合事务。

## 调用方向

- 允许：features、cmd、core 从包顶层使用。
- 禁止：auto_travel 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由闭关/探险命令调用。
- 判据：主动开战/探险、位置一致性。
