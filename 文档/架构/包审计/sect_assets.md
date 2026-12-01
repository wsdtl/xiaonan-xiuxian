# core/sect_assets

## 身份

- 包：`plugins/xiuxian/game/core/sect_assets`
- owner：宗门公共资产、万珍殿捐入/发放、制作资产计划与阵法消耗
- 公开面：SectAssetFailure、SectAssetConflictError、SectAssetEntry、SectAssetError、SectAssetService、SectAssetStatus、SectAssetTransfer、SectAssetVault、ContributionTreasure、DonateProductRequest、CraftAssetRequest、GrantProductRequest、SectCraftAssetPlan、SectFormationConsumptionPlan、SectProductGain

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载宗门资产规则 | 规则错误 |
| `wanzhen(id)` | 人物 | 万珍殿资产视图 | SectAssetError |
| `donate_product/grant_product` | 捐入/发放请求 | 资产转移/回执 | Conflict/Failure |
| `plan_leader_gain/plan_craft/plan_formation_consumption` | 制作/阵法 | 资产计划 | Material/Conflict |
| `has_assets/material_value` | 宗门/材料 | 是否可制作/估值 | 无 |
| `replay_transfer` | 请求 | 已提交转移 | Conflict |

## 错误出口

- SectAssetError 是基类；Conflict 表示并发/回执冲突，SectAssetFailure 表示可映射回执的业务失败。
- 公共资产写入只在本核心事务内完成；页面只读视图。

## 调用方向

- 允许：core 宗门分支、features、cmd、web 从包顶层使用。
- 禁止：sect_assets 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由万珍殿、宗门炼制/设施和宗门战调用。
- 判据：万珍殿流转、宗门炼制、资源生产、宗门战。
