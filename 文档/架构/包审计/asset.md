# core/asset

## 身份

- 包：`plugins/xiuxian/game/core/asset`
- owner：纳戒/背包/灵石、品级、库存变更、修为与器律/阵法储备
- 公开面：AssetCategory、ItemRef、ItemRefError、format_item_ref、GRADE_WIDTH、parse_item_ref、AssetEntry、AssetGrade、AssetService、Choice、Edge、minimum_cost_matching、AssetSnapshot、AssetSortRules、AssetStateError、AssetStatus、AssetSubcategory、CultivationAcquisition、CultivationAcquisitionPlan、CultivationAcquisitionResult、CultivationOwnership、FormationReserveAcquisitionPlan、FormationReserveConsumptionPlan、FormationReserveStack、InventoryAdjustment、InventoryChange、InventoryChangeError、InventoryInsufficientError、CultivationOwnershipMissingError、LawReserveMissingError、InventoryMutationPlan、InventoryStack、LawReserveAcquisitionPlan、LawReserveChangePlan、LawReserveStack

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载品级/分类/规则 | 规则错误 |
| `snapshot(id)` | 人物 | 资产快照 | AssetStateError |
| `spirit_stone_balance/plan_spirit_stone_change` | 人物/变更 | 灵石余额/计划 | 资源错误 |
| `inventory_stacks/plan_inventory_changes` | 人物/变更 | 库存/变更计划 | InventoryInsufficient/Change |
| `cultivation_ownership/plan_cultivation_acquisitions` | 人物/获取 | 修为归属/计划 | OwnershipMissing |
| `law_reserve_stack/plan_law_reserve_*` | 人物/器律 | 器律储备 | LawReserveMissing |
| `formation_reserve_stack/plan_formation_reserve_*` | 人物/阵法 | 阵法储备 | 资源错误 |
| `ItemRef 解析/格式化` | 编号/引用 | 物品引用 | ItemRefError |

## 错误出口

- ItemRefError 是物品引用语法错误；AssetStateError 是资产状态错误；库存/修为/器律各有专用错误。
- 资产写入只通过变更计划 + 数据库事务；页面只读快照。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：asset 反向 import features/cmd/web。
- 灵石面值、找零、库存变更所有权在本核心。

## 出口与测试

- 无 HTTP/命令出口；由角色/宗门/交易/制作等核心调用。
- 判据：物资事务、角色资源、宗门炼制/资产、交易。
