# core/gathering

## 身份

- 包：`plugins/xiuxian/game/core/gathering`
- owner：采药/采矿共用的采集开始、进度、结算与模式规则
- 公开面：ACTIVITY_RETENTION、GatheredItem、GatheringConflictError、GatheringError、GatheringInactiveError、GatheringLeaderRequiredError、GatheringModeStatus、GatheringProgress、GatheringService、GatheringSettlement、GatheringStartCommand、GatheringStarted、GatheringStateError、GatheringStatus、GatheringUserSummary

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载采药/采矿模式 | 规则错误 |
| `mode_status(kind)` | 采集类型 | 模式状态 | GatheringError |
| `start(command)` | 采集命令 | 开始结果/事务 | Leader/Conflict/State |
| `progress(id)` | 人物 | 采集进度 | Inactive |
| `settle(...)` | 会话/结果 | 结算/回执 | Conflict/State |
| `committed_start` | 请求 | 已提交开始 | Conflict |

## 错误出口

- GatheringError 是基类；LeaderRequired、Inactive、Conflict、State 分别对应领队、无活动、并发、状态。
- 采集写入在核心事务内完成；页面只读进度。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：gathering 反向 import features/cmd/web。
- 采药/采矿共享本核心；命令只按模式触发。

## 出口与测试

- 无 HTTP/命令出口；由采集命令、托管和调度器调用。
- 判据：闭关采药事务、托管批处理、采集页面。
