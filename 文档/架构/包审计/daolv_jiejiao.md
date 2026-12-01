# features/daolv_jiejiao

## 身份

- 包：`plugins/xiuxian/game/features/daolv_jiejiao`
- owner：道侣结交、对话、礼物、邀请、告别与名册
- 公开面：CompanionFailure、CompanionUnknownFailure、CompanionAccessError、CompanionAction、CompanionConversation、CompanionFarewellRequest、CompanionFarewellResult、CompanionGiftRequest、CompanionGiftResult、CompanionInteractionError、CompanionInteractionFeature、CompanionInvitationRequest、CompanionInvitationResult、CompanionRosterView、CompanionView

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `converse_from_text/gift_from_text/invite_from_text/farewell_from_text` | 文本 | 交互结果 | CompanionFailure |
| `inspect/inspect_if_accessible` | 人物/道侣 | 道侣视图 | Access/Unknown |
| `converse/gift/invite/farewell` | 请求 | 交互结果 | InteractionError |
| `actions/farewell_actions/roster` | 页面/道侣 | 动作/名册 | 无 |

## 错误出口

- CompanionInteractionError 是玩法错误；AccessError 表示不可见/不可交互；core 的 CompanionFailure/Unknown 直接复用。
- 互动事务在 core/companion；feature 只编排与展示。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：daolv_jiejiao 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由道侣命令和页面调用。
- 判据：道侣结交、补天/铜雀台、角色传位。
