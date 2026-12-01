# features/chakan_wupin

## 身份

- 包：`plugins/xiuxian/game/features/chakan_wupin`
- owner：百科/物品检索、实体详情、品级预览、武器计时展示
- 公开面：BaikeCatalog、BaikeDetail、BaikeEntry、BaikePrefixRow、BaikeReference、GradePreview、ItemDetail、ItemInspectionFeature、ItemGradeQueryError、ItemInspectionResult、MomentumTiming、WeaponDisplay、describe_weapon_timing

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `inspect(query, user)` | 检索词/人物 | 物品/实体详情 | ItemGradeQueryError |
| `catalog/detail/references` | 无/实体 | 百科目录/详情/引用 | 无 |
| `id_aliases/id_alias_table` | 区段 | 编号别名 | 无 |
| `is_race/enemy_identifiers/inspect_enemy` | 编号 | 种族/敌人 | 无 |
| `related_details/held grades` | 详情/人物 | 关联/持有品级 | 无 |
| `describe_weapon_timing` | 计时 | 展示文本 | 契约错误 |

## 边界

- 只读 core/item_catalog、asset 等公开面；不写资产/位置。
- 页面 `baike` 的数据接口调用本 feature；页面不重新解析规则。

## 出口与测试

- 无 HTTP/命令出口；由百科页面、查看命令调用。
- 判据：百科页面/数据、查看命令、契约形状。
