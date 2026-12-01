# features/tanxian

## 身份

- 包：`plugins/xiuxian/game/features/tanxian`
- owner：普通探险玩法入口、开始/进度/退出/结算投影
- 公开面：ExplorationFailure、ExplorationUnknown、ExplorationEntry、ExplorationFeature、ExplorationFeatureError、ExplorationProgress、ExplorationSettlement、ExplorationStarted、ExplorationUserSummary

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `start/enter_bare` | 人物/请求 | 开始结果 | ExplorationFailure |
| `progress_or_replay/progress` | 人物/请求 | 进度/回执 | Unknown/Failure |
| `exit` | 人物/请求 | 退出结果 | Failure |
| `settle` | 结算命令 | 结算结果 | Failure/Conflict |
| `resources` | 无 | 资源面板 | 无 |
| `enemy_number/weapon_name/item_names` | 编号 | 展示名 | 无 |

## 错误出口

- ExplorationFeatureError 是玩法错误；ExplorationFailure 可映射为玩家回执。
- 开始/结算事务在 core/exploration；feature 只编排和投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：tanxian 反向 import web/cmd；不直接写位置/角色状态。

## 出口与测试

- 无 HTTP/命令出口；由探险命令、页面和托管调用。
- 判据：战果事务、探险页面、托管批处理。
