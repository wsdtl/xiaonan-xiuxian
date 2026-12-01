# features/caiyao

## 身份

- 包：`plugins/xiuxian/game/features/caiyao`
- owner：采药玩法入口；通用采集逻辑在 `features/_gathering`
- 公开面：GatheringFailure、GatheringUnknown、GatheredItem、GatheringEntry、GatheringFeature、GatheringFeatureError、GatheringProgress、GatheringSettlement、GatheringStarted、GatheringUserSummary、HerbGatheringFeature、HerbGatheringFeatureError

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `HerbGatheringFeature` | 依赖 | 采药玩法实例 | GatheringFeatureError |
| 继承自 `_gathering` | 人物/请求 | 开始/进度/结算 | GatheringFailure/Unknown |

## 边界

- caiyao 只提供模式/依赖绑定；开始、进度、结算和错误映射在 `features/_gathering`。
- 采集事务在 core/gathering；feature 不直接写资产。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：caiyao 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由采药命令和托管调用。
- 判据：闭关采药事务、托管批处理。
