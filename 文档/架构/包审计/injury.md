# core/injury

## 身份

- 包：`plugins/xiuxian/game/core/injury`
- owner：长期伤势定义、叠加、战斗结算、恢复与治疗计划
- 公开面：PLAYER_KEY、STATE_TYPE、InjuryChange、InjuryEntry、InjuryError、InjuryEvolution、InjuryService、InjurySource、InjuryStack、InjuryStackChange、InjuryState、InjuryStatus、InjurySummary、InjuryTreatment、companion_subject

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载伤势定义/规则 | 规则错误 |
| `state/summary` | 人物/主体 | 伤势状态/摘要 | InjuryError |
| `restore/serialize/settlement_mutation` | 状态 | 恢复/持久化/结算变更 | 契约错误 |
| `prepared_injuries` | 状态 | 战斗伤势投影 | 契约错误 |
| `evolve` | 战斗结果 | 新伤势状态 | InjuryError |
| `plan_treatment` | 治疗命令 | 恢复计划 | InjuryError |

## 错误出口

- InjuryError 是本包业务错误；战斗结算由 combat 提供参战者伤势，injury 负责长期状态。
- 恢复/治疗事务由核心返回计划，调用方组合数据库提交。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：injury 反向 import features/cmd/web。
- 伤势状态写权限在本核心；页面只读摘要。

## 出口与测试

- 无 HTTP/命令出口；由战斗结算、服丹/治疗和人物页面调用。
- 判据：伤害恢复资源边界、战后三资源、服丹与特殊改造。
