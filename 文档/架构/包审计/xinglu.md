# features/xinglu

## 身份

- 包：`plugins/xiuxian/game/features/xinglu`
- owner：即时行路查询、规划、执行与结果投影
- 公开面：TravelConflictError、TravelError、TravelFeature、TravelQueryError、TravelRequest、TravelResult、LocationView

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `travel(request)` | 起点/终点/境界 | 行路结果/事务 | TravelError/Conflict/Query |

## 错误出口

- TravelError 是基类；TravelQueryError 表示起点/终点/路线不合法，TravelConflictError 表示并发/到达状态变化。
- 行路事务由 core/location 提供；feature 只编排与投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：xinglu 反向 import web/cmd；不直接写位置。

## 出口与测试

- 无 HTTP/命令出口；由行路命令和舆图页面调用。
- 判据：位置一致性、航道周期、舆图页面。
