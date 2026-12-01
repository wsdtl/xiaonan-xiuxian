# features/zongmen_wanzhen

## 身份

- 包：`plugins/xiuxian/game/features/zongmen_wanzhen`
- owner：万珍殿页面、捐入/发放/领取投影
- 公开面：SectAssetFailure、WanzhenFailure、WanzhenUnknown、WanzhenAction、WanzhenFeature、WanzhenFeatureError、WanzhenLookupError、WanzhenOwnProduct、WanzhenPage、WanzhenTransferResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `page/page_actions` | 人物/页 | 万珍殿页面/动作 | FeatureError |
| `enter/donate/grant/claim` | 人物/请求 | 资产流转 | WanzhenFailure |
| `lookup_product/own_products` | 查询 | 物品/产物 | LookupError |

## 错误出口

- WanzhenFeatureError 是玩法错误；WanzhenFailure/WanzhenUnknown 可映射回执；SectAssetFailure 复用 core/sect_assets。
- 资产写入在 core/sect_assets；feature 只做页面与命令编排。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：zongmen_wanzhen 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由万珍殿命令和页面调用。
- 判据：万珍殿流转、宗门资产、页面。
