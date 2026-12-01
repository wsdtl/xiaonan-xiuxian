# core/team

## 身份

- 包：`plugins/xiuxian/game/core/team`
- owner：玩家队伍成员、邀请、队长转移、踢人/离队/解散与队伍状态守卫
- 公开面：INVITATION_STATE、MAIN_KEY、TEAM_STATE、PublicTeamState、TeamConflictError、TeamError、TeamInvitation、TeamMembership、TeamRuleError、TeamService、TeamServiceStatus、TeamSnapshot

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 读取队伍规则/状态 | 规则错误 |
| `membership/pending_invitation/public_many` | 人物 | 队伍/邀请/公开状态 | 无 |
| `invite/accept/reject` | 成员命令 | 事务提交/回执 | TeamError/Conflict/Rule |
| `leave/kick/transfer/disband` | 成员命令 | 事务提交/回执 | TeamError/Conflict/Rule |
| `plan_roster_guard/plan_exclude_members` | 队伍/目标 | 状态变更计划 | TeamRuleError |
| `action_participants` | 人物 | 行动参与者 | 无 |

## 错误出口

- TeamError 是基类；TeamConflictError 表示并发/回执冲突，TeamRuleError 表示队伍规则不允许。
- 队伍状态写权限在本核心；页面/命令只读成员关系。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：team 反向 import features/cmd/web。
- 同行行动通过位置/行动组组合，不在本包直接写位置。

## 出口与测试

- 无 HTTP/命令出口；由队伍命令和同行玩法调用。
- 判据：队伍同行边界、托管、宗门战/行动组。
