# core/promotion

## 身份

- 包：`plugins/xiuxian/game/core/promotion`
- owner：基础物品升品规则、报价、材料缺口方案
- 公开面：MaterialPlan、MaterialRequirement、PromotionError、PromotionService、PromotionStatus、PromotionUnavailableError、UpgradeLine、UpgradePlan

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载升品规则/报价 | 规则错误 |
| `plan_upgrade(...)` | 人物/物品/目标 | 升品计划 | PromotionError/Unavailable |
| `plan_requirements(...)` | 目标/数量 | 材料缺口方案 | PromotionError |

## 错误出口

- PromotionError 是基类；PromotionUnavailableError 表示该物品/品级不可升品。
- 只报价与计划；资产扣减由 asset/事务组合。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：promotion 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由升品命令与页面调用。
- 判据：物资事务、角色资源、升品/培养。
