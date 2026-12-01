# features/caikuang

## 身份

- 包：`plugins/xiuxian/game/features/caikuang`
- owner：采矿玩法入口；通用采集逻辑在 `features/_gathering`
- 公开面：GatheredItem、GatheringProgress、GatheringSettlement、GatheringStarted、GatheringUserSummary、OreGatheringFeature、OreGatheringFeatureError

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `OreGatheringFeature` | 依赖 | 采矿玩法实例 | OreGatheringFeatureError |
| 继承自 `_gathering` | 人物/请求 | 开始/进度/结算 | GatheringFailure |

## 边界

- caikuang 只绑定采矿模式；开始、进度、结算和错误映射在 `features/_gathering`。
- 采集事务在 core/gathering；不直接写资产。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：caikuang 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由采矿命令和托管调用。
- 判据：闭关采药事务、托管批处理。
