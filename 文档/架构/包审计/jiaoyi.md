# features/jiaoyi

## 身份

- 包：`plugins/xiuxian/game/features/jiaoyi`
- owner：货架入口、总览/分页/购买投影
- 公开面：CategoryMissing、PurchaseSyntax、TradeError、TradeFailure、TradeUnknown、TradeFeature、TradeFeatureError、TradeOverview、TradePage、TradeProduct、TradePurchaseCommand、TradePurchaseResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter_query(id, text)` | 人物/命令 | 查询入口 | TradeFeatureError |
| `overview/page` | 人物/分类/页码 | 总览/分页 | TradeFailure |
| `purchase(command)` | 购买命令 | 结果/回执 | TradeFailure |
| `purchase_command` / `purchase_reference` | 商品 | 命令原文 | 无 |

## 错误出口

- TradeFeatureError 是玩法错误；交易业务失败复用 core/trade 的 TradeFailure/Unknown。
- 只读货架与购买投影；扣款/交付由 core/trade 事务完成。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：jiaoyi 反向 import web/cmd；不直接写资产。

## 出口与测试

- 无 HTTP/命令出口；由货架页面、交易命令调用。
- 判据：物资事务、货架页面、交易命令。
