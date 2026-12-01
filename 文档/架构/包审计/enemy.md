# core/enemy

## 身份

- 包：`plugins/xiuxian/game/core/enemy`
- owner：敌人实例/分组生成、掉落与奖励投影
- 公开面：EnemyDrop、EnemyGroup、EnemyInstance、EnemyReward、EnemyService、EnemyStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载敌人定义/构筑 | 规则错误 |
| `generate/generate_category` | 类别/种子 | 敌人实例 | 规则错误 |
| `generate_groups` | 分组规则 | 敌人组 | 规则错误 |
| `races/status` | 无 | 种族/状态 | 无 |

## 错误出口

- 无专用公开 Error；非法定义/类别抛规则错误。
- 只读生成与奖励投影；不写玩家状态。

## 调用方向

- 允许：core、features、cmd 从包顶层使用。
- 禁止：enemy 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由探险/战斗/宗门战调用。
- 判据：主动开战、探险、战斗内容。
