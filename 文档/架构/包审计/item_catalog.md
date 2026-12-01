# core/item_catalog

## 身份

- 包：`plugins/xiuxian/game/core/item_catalog`
- owner：物品目录、按编号/名称查询、分类、武器展示文本
- 公开面：MomentumTiming、WeaponDisplay、weapon_display、ItemCatalogError、ItemCatalogService、ItemCatalogStatus、ItemDetail、ItemNameAmbiguousError、ItemNotFoundError、ItemSummary、MATERIAL_CATEGORIES、MATERIAL_CATEGORY_SET

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载物品目录/分类 | 规则错误 |
| `get(item_id)` | 编号 | 物品详情 | ItemNotFound |
| `find_by_name(name)` | 名称 | 候选摘要 | ItemNameAmbiguous |
| `inspect/inspect_entity` | 编号/名称 | 物品/实体详情 | NotFound/Ambiguous |
| `category(name)` | 分类 | 分类摘要 | 规则错误 |
| `weapon_display` | 武器数据 | 展示投影 | 契约错误 |

## 错误出口

- ItemCatalogError 是基类；ItemNotFoundError、ItemNameAmbiguousError 是公开子类。
- 只读目录；不写资产。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：item_catalog 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由百科、战斗、资产、交易调用。
- 判据：契约形状、百科页面、战斗构筑。
