# core/character

## 身份

- 包：`plugins/xiuxian/game/core/character`
- owner：角色创建、成长、服役/突破、装备、战斗投影与公共资料
- 公开面：`CharacterAbsorptionPlan`、`CharacterAlreadyExistsError`、`CharacterAssemblyPlan`、`CharacterBattleMedicinePlan`、`CharacterBattlePlan`、`CharacterBreakthroughCorrectionPlan`、`CharacterBreakthroughPlan`、`CharacterBreakthroughPreview`、`CharacterContributionPlan`、`CharacterCreateCommand`、`CharacterCreationError`、`CharacterCreationResult`、`CharacterCultivationError`、`CharacterSpiritStoneInsufficientError`、`CharacterMedicineSettingUnchangedError`、`CharacterRedemptionLimitError`、`CharacterEquipPlan`、`CharacterFiveElementsPlan`、`CharacterGenderPlan`、`CharacterGrowthPlan`、`CharacterIdentityPlan`、`CharacterInputError`、`CharacterLawPlan`、`CharacterMedicineSettingPlan`、`CharacterNotFoundError`、`CharacterProfile`、`CharacterPublicProfile`、`CharacterRecoveryPlan`、`CharacterRedemptionPlan`、`CharacterRetreatPlan`、`CharacterService`、`CharacterSlotPlan`、`CharacterSpiritStonePlan`、`CharacterStateError`、`WeaponRetentionError`、`CharacterStatus`、`CharacterSuccessionPlan`、`EquippedContent`、`InventorySummary`、`WeaponProfile`、`load_races`、`select_profile`

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载种族与规则，状态 | `CharacterCreationError`/规则错误 |
| `profile(public_profiles)` | 人物/批量 | 私有或公开资料 | `CharacterNotFoundError` |
| `create(command)` | 建档命令 | 创建结果/幂等回执 | `CharacterAlreadyExistsError`、`CharacterInputError` |
| `combatant(...)` | 构筑读取 | 战斗投影 | 规则/输入错误 |
| `plan_growth/plan_absorb_experience` | 结算命令 | 成长计划 | `CharacterCultivationError` |
| `plan_recovery/plan_retreat_settlement` | 结算命令 | 恢复计划 | 状态错误 |
| `plan_equip/plan_assembly/plan_weapon_*` | 装备/装配与武器交割 | 装备计划或 `WeaponRecyclePlan` | `WeaponRetentionError` |
| `plan_breakthrough/breakthrough_preview` | 突破命令 | 预览/计划 | 状态/资源错误 |
| `plan_spirit_stone/plan_contribution` | 资源变更 | 资源计划 | `CharacterSpiritStoneInsufficientError` |
| `plan_identity/succession/gender/five_elements` | 身份变更 | 身份计划 | 状态错误 |

## 错误出口

- `CharacterCreationError`：建档/输入/已存在。
- `CharacterStateError`：状态、武器保留、修炼资源、突破。
- `CharacterNotFoundError`：读不到角色。
- 调用方按错误类别映射回执，不解析内部文本。

## 调用方向

- 允许：core 服务、features、cmd、web 从包顶层导入类型/服务。
- 禁止：character 反向 import features/cmd/web。
- 角色状态写权限在 core；页面只读公开资料。

## 出口与测试

- 无 HTTP/命令出口；由命令/玩法服务调用。
- 判据：契约形状、培养升品、服丹/改造、生育传位、战斗资源、页面公开范围。
