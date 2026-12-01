# core/alchemy

## 身份

- 包：`plugins/xiuxian/game/core/alchemy`
- owner：炼丹配方、材料评估、预览与炼丹事务
- 公开面：AlchemyAssessment、AlchemyConflictError、AlchemyError、AlchemyMaterial、AlchemyMaterialError、AlchemyMissingMaterial、AlchemyOverview、AlchemyPreview、AlchemyRecipe、AlchemyRecipeEntry、AlchemyRecipeList、AlchemyResult、AlchemyService、AlchemyStatus、AlchemyUnavailableError

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载配方/炉具规则 | 规则错误 |
| `categories/recipes/recipe/requirements` | 分类/配方 | 配方目录与需求 | Material/Unavailable |
| `assess/overview/list_recipes/preview` | 人物/选择 | 评估/总览/预览 | Conflict/Material |
| `refine(command)` | 炼丹命令 | 事务结果/回执 | Conflict/Material/Unavailable |

## 错误出口

- AlchemyError 是基类；Conflict、Material、MissingMaterial、Unavailable 分别对应并发、材料、缺料、不可用。
- 事务冲突先查回执，再决定回放或抛冲突。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：alchemy 反向 import features/cmd/web。
- 材料与成品写入只在核心事务内完成；页面只读预览。

## 出口与测试

- 无 HTTP/命令出口；由炼丹命令与宗门炼制页面调用。
- 判据：个人炼制事务、宗门炼制、炼丹页面。
