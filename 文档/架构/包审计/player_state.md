# core/player_state

## 身份

- 包：`plugins/xiuxian/game/core/player_state`
- owner：玩家多类型状态、状态转换、守卫规则与行为开始/结束
- 公开面：STATE_KEY、STATE_TYPE、PlayerStateCharacterMissingError、PlayerStateConflictError、PlayerStateError、PlayerStateRuleError、PlayerStateService、PlayerStateServiceStatus、PlayerStateSnapshot、PublicPlayerState、StateContextUpdateCommand、StateGuardFailure、StateGuardFailureKind、StateGuardResult、StateSlot、StateTransitionCommand、StateTransitionPlan、StateTransitionResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载状态定义/守卫 | PlayerStateError |
| `current/current_many/public_many` | 人物 | 状态快照 | CharacterMissing |
| `session_active/state_type` | 人物/状态 | 活动状态/类型 | 无 |
| `authorize/authorize_many/plan_guard` | 守卫规则 | 守卫结果/计划 | Rule/Conflict |
| `plan_context_update` | 上下文变更 | 上下文计划 | Rule |
| `transition/plan_transition` | 状态转换 | 结果/计划 | Rule/Conflict |
| `finish_behavior/interrupt_behavior` | 行为 | 状态结束/打断 | Rule/Conflict |

## 错误出口

- PlayerStateError 是基类；CharacterMissing、Conflict、Rule 分别对应无角色、并发、守卫规则不允许。
- 状态写入只通过计划 + 数据库事务；页面只读公开状态。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：player_state 反向 import features/cmd/web。
- 活动/行动状态的事实在本核心；活动实现只调用状态转换。

## 出口与测试

- 无 HTTP/命令出口；由行动、托管、闭关/采集/探险等调用。
- 判据：状态守卫、闭关采药、托管、宗门战。
