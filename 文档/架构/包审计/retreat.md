# core/retreat

## 身份

- 包：`plugins/xiuxian/game/core/retreat`
- owner：多人闭关开始、进度、生命周期、结算与领悟
- 公开面：ACTIVITY_RETENTION、RetreatCharacterSummary、RetreatConflictError、RetreatError、RetreatInsight、RetreatInactiveError、RetreatLeaderRequiredError、RetreatProgress、RetreatService、RetreatSettlement、RetreatStartCommand、RetreatStarted、RetreatStateError、RetreatStatus、RetreatUserSummary

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载闭关规则/时长 | 规则错误 |
| `start(command)` | 闭关命令 | 开始结果/事务 | Leader/Conflict/State |
| `progress(id)` | 人物 | 闭关进度 | Inactive |
| `lifecycle(id)` | 人物 | 生命周期 | Inactive |
| `settle(...)` | 会话/结果 | 结算/回执 | Conflict/State |
| `committed_start` | 请求 | 已提交开始 | Conflict |

## 错误出口

- RetreatError 是基类；LeaderRequired、Inactive、Conflict、State 分别对应领队、无活动、并发、状态。
- 闭关写入在核心事务内完成；页面只读进度。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：retreat 反向 import features/cmd/web。
- 个人/多人闭关共用本核心；命令只触发。

## 出口与测试

- 无 HTTP/命令出口；由闭关命令、托管和调度器调用。
- 判据：闭关采药事务、托管批处理、角色成长。
