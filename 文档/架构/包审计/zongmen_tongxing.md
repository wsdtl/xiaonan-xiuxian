# features/zongmen_tongxing

## 身份

- 包：`plugins/xiuxian/game/features/zongmen_tongxing`
- owner：宗门同行页面、组队/加入/离队/踢人/解散投影
- 公开面：FollowFailure、FollowUnknown、SectFollowAction、SectFollowFeature、SectFollowFeatureError、SectFollowMemberView、SectFollowPage、SectFollowResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `page/page_actions` | 人物/页 | 同行页面/动作 | FeatureError |
| `enter` | 人物/请求 | 进入结果 | FollowFailure |
| `assemble/join/leave/kick/disband` | 人物/请求 | 同行操作 | FollowFailure |

## 错误出口

- SectFollowFeatureError 是玩法错误；FollowFailure 可映射回执，FollowUnknown 表示目标/状态未知。
- 同行事务在 core/sect；feature 只做页面与操作投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：zongmen_tongxing 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由宗门同行命令和页面调用。
- 判据：队伍同行、宗门战、位置一致性。
