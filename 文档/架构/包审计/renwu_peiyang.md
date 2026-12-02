# features/renwu_peiyang

## 身份

- 包：`plugins/xiuxian/game/features/renwu_peiyang`
- owner：人物培养/突破/装备/器律/武器赠送入口与结果投影
- 公开面：WeaponFailure、WeaponUnknown、BreakthroughCandidate、BreakthroughOffer、CharacterBreakthroughRequest、CharacterBreakthroughResult、CharacterCultivationConflictError、CharacterCultivationFeature、CharacterCultivationFeatureError、CharacterEquipRequest、CharacterEquipResult、CharacterLawRequest、CharacterLawResult、WeaponGiftResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `breakthrough_offer/breakthrough` | 人物/请求 | 突破候选/结果 | Conflict/FeatureError |
| `resolve_use_target/use` | 人物/文本 | 使用目标/结果 | FeatureError |
| `equip/weapon_inventory/equip_weapon` | 人物/请求 | 装备计划/结果 | WeaponFailure |
| `forge_law` | 器律请求 | 炼制结果 | FeatureError |
| `gift_weapon` | 人物/目标 | 赠送结果 | WeaponFailure |

## 错误出口

- CharacterCultivationFeatureError 是玩法错误；Conflict 表示并发；WeaponFailure 可映射回执。
- 培养/装备/器律/赠送事务在 core/character + asset；feature 只做入口与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：renwu_peiyang 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由培养/装备/器律/赠送命令调用。
- 判据：培养升品、装备/武器、物资事务。
