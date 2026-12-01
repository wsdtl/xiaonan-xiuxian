# core/trade

## 身份

- 包：`plugins/xiuxian/game/core/trade`
- owner：地点货架、商品分类、购买事务与交付计划
- 公开面：CategoryMissing、PageInvalid、PurchaseSyntax、QuerySyntax、TradeFailure、TradeUnknown、TradeCategorySummary、TradeConflictError、TradeError、TradeOverview、TradePage、TradeProduct、TradePurchaseCommand、TradePurchaseResult、TradeService、TradeStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载货架与购买规则 | 规则错误 |
| `overview(id)` | 人物 | 地点/灵石/分类总览 | 无 |
| `page(id, category, page)` | 人物/分类/页码 | 分页商品 | Category/Page/Query |
| `purchase(command)` | 购买命令 | 事务结果/回执 | Conflict/Syntax/Failure |

## 错误出口

- TradeError 是基类；TradeConflictError 表示并发/回执冲突。
- TradeFailure 子类对应分类、页码、语法、未知商品。
- 购买事务冲突先查回执，再决定回放或抛冲突。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：trade 反向 import features/cmd/web。
- 扣款/交付只在本核心事务内完成；web 只读货架。

## 出口与测试

- 无 HTTP/命令出口；由货架页面和交易命令调用。
- 判据：物资事务边界、货架页面、交易命令。
