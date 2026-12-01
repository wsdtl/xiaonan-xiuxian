# core/sect

## 身份

- 包：`plugins/xiuxian/game/core/sect`
- owner：宗门成员关系、邀请、职位、退宗/解散与跟随关系
- 公开面：`InvitationMissing`、`NotMember`、`NotSurface`、`SectChanged`、`SectFailure`、`TargetBusy`、`TargetMissing`、`TargetNotFound`、`PublicSectFollowState`、`SectConflictError`、`SectError`、`SectFollowMembership`、`SectFollowSnapshot`、`SectInvitation`、`SectMember`、`SectService`、`SectServiceStatus`、`SectSnapshot`

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 读取宗门规则与状态 | 规则/初始化错误 |
| `membership/membership_many` | 人物 | 成员关系 | 无 |
| `sect/members` | 宗门 | 宗门/成员快照 | 无 |
| `follow/follow_membership` | 宗门/人物 | 跟随快照 | 无 |
| `create/invite/accept/reject` | 成员命令 | 事务提交/回执 | `SectFailure` 子类 |
| `leave/kick/appoint/remove_elder/transfer` | 成员命令 | 事务提交/回执 | `SectFailure` 子类 |
| `disband` | 宗主/请求 | 解散事务 | `SectChanged`、`StorageNotEmpty` |
| `plan_space_access/assemble/join_follow/...` | 空间/跟随 | 位置/跟随变更 | `SectFailure` 子类 |

## 错误出口

- `SectError` 是基类；`SectConflictError` 表示并发/状态变化。
- `SectFailure` 用于可映射为玩家回执的业务失败，公开子类按场景命名。
- 事务操作先查提交回执，冲突时只回放匹配结果。

## 调用方向

- 允许：core 宗门分支、features、cmd、web 从包顶层导入。
- 禁止：sect 反向 import features/cmd/web。
- 宗门成员和跟随关系写权限在本核心；页面只读。

## 出口与测试

- 无 HTTP/命令出口；由宗门命令与玩法服务调用。
- 判据：万珍殿流转、宗门战、藏经阁、资源生产、同行/空间访问。
