# core/exploration

## 身份

- 包：`plugins/xiuxian/game/core/exploration`
- owner：普通探险开始、进度、生命周期、结算与回执
- 公开面：ACTIVITY_RETENTION、ExplorationCharacterSummary、ExplorationConflictError、ExplorationError、ExplorationLeaderRequiredError、ExplorationNoActiveError、ExplorationNotFinishedError、ExplorationProgress、ExplorationService、ExplorationSettlement、ExplorationStartCommand、ExplorationStarted、ExplorationStateError、ExplorationStatus、ExplorationUserSummary

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载探险规则/地点 | 规则错误 |
| `start(command)` | 探险命令 | 开始结果/事务 | Leader/Conflict/State |
| `progress(id)` | 人物 | 探险进度 | NoActive |
| `lifecycle(id)` | 人物 | 生命周期状态 | NoActive |
| `settle(...)` | 会话/结果 | 结算事务/回执 | NotFinished/Conflict |
| `committed_start(...)` | 请求 | 已提交开始回执 | Conflict |

## 错误出口

- ExplorationError 是基类；LeaderRequired、NoActive、NotFinished、Conflict、State 分别对应领队、无活动、未结束、并发、状态错误。
- 开始/结算事务先查回执，再决定回放或抛冲突。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：exploration 反向 import features/cmd/web。
- 战斗只给结果；探险核心拥有活动状态与结算。

## 出口与测试

- 无 HTTP/命令出口；由探险命令、托管和调度器调用。
- 判据：战斗战果事务、托管批处理、探险页面。
