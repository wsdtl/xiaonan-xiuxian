# features/daolv_peiyang

## 身份

- 包：`plugins/xiuxian/game/features/daolv_peiyang`
- owner：道侣培养、突破报价/执行、器律炼制
- 公开面：CompanionBreakthroughCandidate、CompanionBreakthroughOffer、CompanionBreakthroughRequest、CompanionBreakthroughResult、CompanionCultivationConflictError、CompanionCultivationFeature、CompanionCultivationFeatureError、CompanionCultivationView、CompanionLawRequest、CompanionLawResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `inspect(id)` | 人物 | 培养视图 | FeatureError |
| `breakthrough_offer/breakthrough` | 人物/请求 | 突破候选/结果 | Conflict/FeatureError |
| `forge_law(request)` | 器律请求 | 炼制结果 | FeatureError |

## 错误出口

- FeatureError 是玩法错误；Conflict 表示并发/版本变化。
- 培养/突破/器律事务在 core/companion；feature 只做预览与编排。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：daolv_peiyang 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由道侣培养/突破命令调用。
- 判据：道侣培养、角色培养、宗门战。
