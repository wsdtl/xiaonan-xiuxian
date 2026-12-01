# core/companion

## 身份

- 包：`plugins/xiuxian/game/core/companion`
- owner：道侣定义、关系、邀请/告别/断缘、成长/突破/战斗/礼物
- 公开面：CompanionFailure、CompanionUnknownFailure、CompanionStateChanged、GiftItemAmbiguous、GiftItemMissing、GiftItemNotInRing、GiftGradeAmbiguous、GiftGradeInvalid、GiftQuantity、GiftStockShort、GiftSyntax、MissingCompanion、CompanionAway、CompanionNotFound、CompanionRequestConflict、ActiveCompanion、ActiveCompanionInstance、CompanionBattleMedicinePlan、CompanionBattlePlan、CompanionBreakthroughCorrectionPlan、CompanionBreakthroughPlan、CompanionBreakthroughPreview、CompanionCultivationError、CompanionMedicineSettingUnchangedError、NoActiveCompanionError、CompanionCultivationResetPlan、CompanionDefinition、CompanionDialogue、CompanionError、CompanionFarewellError、CompanionFarewellPlan、CompanionGiftError、CompanionGiftPlan、CompanionGrowthPlan、CompanionInstance、CompanionInvitationError、CompanionInvitationPlan、CompanionLawPlan、CompanionMedicineSettingPlan、CompanionNotFoundError、CompanionRecoveryPlan、CompanionRelation、CompanionRetreatPlan、CompanionReward、CompanionRules、CompanionService、CompanionSeverancePlan、CompanionStateError、CompanionStatus、InvitedCompanion、LocalCultivator

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize/status/rules/definition` | 无/编号 | 规则与定义 | CompanionError |
| `relation/invited/active/instance` | 人物/道侣 | 关系/实例 | NotFound/Away |
| `combatant/active_instance` | 人物 | 战斗投影 | State/Error |
| `plan_growth/plan_breakthrough/plan_recovery` | 结算 | 成长/突破/恢复计划 | Cultivation/State |
| `plan_gift/plan_invitation/plan_farewell/plan_severance` | 关系命令 | 关系计划 | Gift/Invitation/Farewell |
| `plan_battle_settlement/plan_retreat_settlement` | 结算 | 道侣战斗/闭关计划 | State/Conflict |

## 错误出口

- CompanionError 是基类；CompanionFailure 是可映射回执的业务失败，StateChanged 表示并发/状态变化，NotFound/Away 表示道侣不存在/不在。
- 道侣状态写权限在本核心；页面只读关系/实例。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：companion 反向 import features/cmd/web。
- 礼物库存校验由 asset 提供；关系/实例事务在本核心。

## 出口与测试

- 无 HTTP/命令出口；由道侣命令、补天/铜雀台、页面调用。
- 判据：道侣结交/培养/使用、补天、铜雀台、角色传位。
