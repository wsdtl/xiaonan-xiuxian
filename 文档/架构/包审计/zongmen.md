# features/zongmen

## 身份

- 包：`plugins/xiuxian/game/features/zongmen`
- owner：宗门页面、创建/邀请/接受/离宗/踢人/转交/职位/解散投影
- 公开面：SectChanged、SectFailure、SectAction、SectFeature、SectFeatureError、SectMemberView、SectOperationResult、SectPage

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `page/page_actions` | 人物/页 | 宗门页面/动作 | SectFeatureError |
| `enter/create/invite` | 人物/请求 | 操作结果 | SectFailure |
| `accept/reject/leave/kick` | 人物/请求 | 操作结果 | SectFailure |
| `transfer/appoint_elder/remove_elder/disband` | 人物/请求 | 操作结果 | SectFailure |

## 错误出口

- SectFeatureError 是玩法错误；SectFailure/SectChanged 来自 core/sect，可映射回执。
- 宗门状态事务在 core/sect；feature 只做页面和操作投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：zongmen 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由宗门命令和页面调用。
- 判据：宗门关系、万珍殿/藏经阁/宗门战、页面。
