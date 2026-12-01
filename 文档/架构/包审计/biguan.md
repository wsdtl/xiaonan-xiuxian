# features/biguan

## 身份

- 包：`plugins/xiuxian/game/features/biguan`
- owner：多人闭关玩法入口、开始/进度/退出/结算投影
- 公开面：RetreatFailure、RetreatUnknown、RetreatEntry、RetreatFeature、RetreatFeatureError、RetreatInsight、RetreatProgress、RetreatSettlement、RetreatStarted、RetreatUserSummary

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `start/enter_bare` | 人物/请求 | 开始结果 | RetreatFailure |
| `progress_or_replay/progress` | 人物/请求 | 进度/回执 | Unknown/Failure |
| `exit` | 人物/请求 | 退出结果 | Failure |
| `settle` | 结算命令 | 结算结果 | Failure/Conflict |
| `resources/active_rounds` | 无/剩余秒 | 资源/回合 | 无 |
| `cultivation_names` | 境界 | 展示名 | 无 |

## 错误出口

- RetreatFeatureError 是玩法错误；RetreatFailure 可映射为玩家回执。
- 闭关事务在 core/retreat；feature 只编排和投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：biguan 反向 import web/cmd；不直接写角色状态。

## 出口与测试

- 无 HTTP/命令出口；由闭关命令、页面和托管调用。
- 判据：闭关采药事务、托管批处理、角色成长。
