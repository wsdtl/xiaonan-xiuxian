# features/liandan

## 身份

- 包：`plugins/xiuxian/game/features/liandan`
- owner：炼丹命令入口、配方目录、预览与结果投影
- 公开面：AlchemyFeature、AlchemyEntry、AlchemyFeatureError、AlchemyOverview、AlchemyPreview、AlchemyRecipeList、AlchemyResult、AlchemyMaterial

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter_direct/enter_catalog` | 人物/命令 | 入口结果 | AlchemyFeatureError |
| `overview/recipes/preview` | 人物/配方 | 总览/目录/预览 | AlchemyFeatureError |
| `refine` | 炼丹命令 | 结果/回执 | AlchemyFeatureError |

## 错误出口

- AlchemyFeatureError 是玩法错误，映射 core/alchemy 的业务失败。
- 配方、材料、成品事务在 core/alchemy；feature 只做入口与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：liandan 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由炼丹命令调用。
- 判据：个人炼制事务、炼丹页面。
