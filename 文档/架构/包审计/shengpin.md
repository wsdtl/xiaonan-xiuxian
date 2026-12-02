# features/shengpin

## 身份

- 包：`plugins/xiuxian/game/features/shengpin`
- owner：基础物品升品入口、报价/材料方案、执行投影
- 公开面：UpgradeFailure、UpgradeUnknown、CraftingPlan、MaterialPlanView、ShengpinError、ShengpinFeature、ShengpinResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter_upgrade/enter_plan` | 人物/文本 | 入口结果 | ShengpinError |
| `upgrade/upgrade_from_text` | 升品命令 | 结果/回执 | UpgradeFailure |
| `plan_crafting/plan_material/resolve_item_id` | 物品/目标 | 报价/材料方案 | ShengpinError |

## 错误出口

- ShengpinError 是玩法错误；UpgradeFailure 可映射回执，UpgradeUnknown 表示目标/物品未知。
- 扣减与升品事务在 core/promotion + asset；feature 只做入口与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：shengpin 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由升品命令调用。
- 判据：物资事务、角色资源、升品/培养。
