# core/duel

## 身份

- 包：`plugins/xiuxian/game/core/duel`
- owner：玩家切磋挑战、接受/拒绝/撤回、战斗事务
- 公开面：TargetMissing、DuelFailure、DuelUnknown、DuelChallenge、DuelError、DuelResult、DuelService、DuelStartCommand

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `resolve_target` | 人物/查询 | 目标 internal_id | TargetMissing |
| `start(command)` | 切磋命令 | 挑战/事务 | DuelFailure |
| `accept/reject/withdraw` | 人物/请求 | 结果/战书状态 | DuelFailure/Unknown |

## 错误出口

- DuelError 是基类；DuelFailure 是可映射回执的业务失败，DuelUnknown 表示战书/目标不存在，TargetMissing 表示目标找不到。
- 战斗结算由 combat 提供；切磋拥有战书与参与关系。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：duel 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由切磋命令和页面调用。
- 判据：切磋主动开战、战果事务、页面。
