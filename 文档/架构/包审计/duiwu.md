# features/duiwu

## 身份

- 包：`plugins/xiuxian/game/features/duiwu`
- owner：队伍页面/邀请/接受/离队/踢人/转交/解散投影
- 公开面：TeamChanged、TeamFailure、TeamAction、TeamFeature、TeamFeatureError、TeamInvitationView、TeamMemberView、TeamOperationResult、TeamPage

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `page/page_actions` | 人物/时间 | 队伍页面/动作 | TeamFeatureError |
| `enter/invite/accept/reject` | 人物/请求 | 操作结果 | TeamFailure |
| `leave/kick/transfer/disband` | 人物/请求 | 操作结果 | TeamFailure |

## 错误出口

- TeamFeatureError 是玩法错误；TeamFailure 是可映射回执的业务失败，TeamChanged 表示并发/状态变化。
- 队伍状态事务在 core/team；feature 只做页面与操作投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：duiwu 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由队伍命令和页面调用。
- 判据：队伍同行、托管批处理、宗门战。
