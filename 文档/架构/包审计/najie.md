# features/najie

## 身份

- 包：`plugins/xiuxian/game/features/najie`
- owner：纳戒首页、分类/子类/分页、灵石视图、查询入口
- 公开面：AssetUnavailable、NajieFailure、NajieCategorySummary、NajieEntry、NajieFeature、NajieHome、NajiePage、SpiritStoneGrade、SpiritStoneView、NajieQueryError、NajieStateError、NajieSubcategorySummary

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter_query` | 人物/文本 | 查询入口 | NajieQueryError |
| `home/spirit_stone/page` | 人物/分类/页 | 首页/灵石/分页 | NajieStateError |

## 错误出口

- NajieQueryError 是查询语法错误；NajieStateError 表示资产不可用/状态失败；NajieFailure 可映射回执。
- 资产快照来自 core/asset；feature 只读并投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：najie 反向 import web/cmd；不直接改库存。

## 出口与测试

- 无 HTTP/命令出口；由纳戒/背包命令调用。
- 判据：角色资源、物资事务、查看命令。
