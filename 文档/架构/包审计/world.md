# core/world

## 身份

- 包：`plugins/xiuxian/game/core/world`
- owner：地点/区域/地形/海拔、舆图与行路规划
- 公开面：CRAFT_KINDS、CraftFacility、CraftKind、JourneyMetrics、JourneyPassageSegment、JourneyPlan、JourneyQuery、LocationQuery、LocationView、MapCoordinateBand、MapLocation、MapRegion、MapRoad、MapTerrainZone、WORLD_CONTRACT_DATASET、WORLD_CONTRACT_NAME、WORLD_CONTRACT_PATH、WorldMapView、WorldQueryError、WorldQueryReason、WorldService、WorldStatus

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载地点/区域/地形 | WorldQueryError |
| `map_view` | 无 | 舆图视图 | 规则错误 |
| `locate(query)` | 坐标/地点 | 地点视图 | WorldQueryError |
| `plan_journey(query)` | 起点/终点/境界 | 行路计划 | WorldQueryError |
| `feature_config/facility_count` | 功能 | 配置/设施数 | 无 |
| `altitude_unit/rounded_distance_li` | 数值 | 单位/距离 | 无 |

## 错误出口

- WorldQueryError 携带 WorldQueryReason，表示坐标/道路/地点不可达。
- 只读世界事实；不写位置。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：world 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由位置、行路、舆图页面/命令调用。
- 判据：航道周期、位置一致性、舆图页面。
