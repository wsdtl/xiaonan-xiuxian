# features/xiantian_lingbao

## 身份

- 包：`plugins/xiuxian/game/features/xiantian_lingbao`
- owner：先天灵宝图鉴/详情、分页解析与装备投影
- 公开面：TreasureFailure、TreasureUnknown、InnateTreasureEquipRequest、InnateTreasureEquipResult、InnateTreasureFeature、InnateTreasureFeatureConflictError、InnateTreasureFeatureError、InnateTreasureView、InnateTreasure

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `inspect_from_text/catalog_from_text` | 文本页码 | 图鉴/详情 | PageInvalid |
| `inspect/catalog` | 人物/页码 | 图鉴/详情 | FeatureError |
| `equip(request)` | 装备请求 | 装备结果/回执 | Conflict/FeatureError |

## 错误出口

- InnateTreasureFeatureError 是玩法错误；Conflict 表示并发；TreasureFailure 可映射回执，TreasureUnknown 表示灵宝未知。
- 灵宝状态写入在 core/innate_treasure；feature 只做图鉴与装备投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：xiantian_lingbao 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由灵宝命令/页面调用。
- 判据：灵宝页面、角色资源、宗门战。
