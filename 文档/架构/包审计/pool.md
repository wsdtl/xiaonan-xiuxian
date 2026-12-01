# core/pool

## 身份

- 包：`plugins/xiuxian/game/core/pool`
- owner：资源池候选展开、逆权重抽取、种子复现
- 公开面：ALLOW_REPEATS、EXPAND_DEDUPLICATED、PoolEntry、PoolRequest、PoolResult、PoolService、PoolStatus、inverse_weighted_sample

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载资源池 | 规则错误 |
| `draw(request)` | PoolRequest | 抽取结果 | 参数/池错误 |
| `draw_pools/draw_item_category` | 池/分类 | 抽取结果 | 参数/池错误 |
| `inverse_weighted_sample` | 候选/种子 | 抽中编号 | 参数错误 |

## 错误出口

- 无专用公开 Error 类；非法池/参数抛 ValueError。
- 随机必须带种子，结果可复现；不写玩家状态。

## 调用方向

- 允许：core、features、cmd 从包顶层使用。
- 禁止：pool 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由采集、探险、掉落、战斗奖励调用。
- 判据：资源生产、采集、战斗奖励、战斗内核。
