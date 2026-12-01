# features/lianzhen

## 身份

- 包：`plugins/xiuxian/game/features/lianzhen`
- owner：炼阵入口、阵法目录、预览与成阵投影
- 公开面：FormationEntry、FormationCraftFeature、FormationCraftFeatureError、FormationOverview、FormationPreview、FormationResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter/enter_catalog/grade_prefix` | 人物/文本 | 入口/品级前缀 | FormationCraftFeatureError |
| `overview/preview/form` | 人物/阵法 | 总览/预览/成阵 | FormationCraftFeatureError |

## 错误出口

- FormationCraftFeatureError 是玩法错误，映射 core/formation 的业务失败。
- 阵法/材料/成阵事务在 core/formation；feature 只做入口与投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：lianzhen 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由演阵台/炼阵命令调用。
- 判据：演阵台页面、宗门炼制、阵法。
