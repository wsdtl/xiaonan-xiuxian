# core/location

## 身份

- 包：`plugins/xiuxian/game/core/location`
- owner：玩家地表位置写权限、空间变更与附近查询
- 公开面：`GroupLocationMoveCommand`、`GroupLocationMoveResult`、`LocationConflictError`、`LocationError`、`LocationMissingError`、`LocationMoveCommand`、`LocationMoveResult`、`LocationService`、`LocationServiceStatus`、`NearbyPlayerCandidates`、`NearbyPlayerLocation`、`PlayerLocation`、`SpaceChangeCommand`、`SpaceChangeResult`

## 公开函数

| 函数/方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 读取位置规则并初始化 | `RuntimeError`、`JsonDataError` |
| `status()` | 无 | `LocationServiceStatus` | 无 |
| `initial_mutation(id, xy)` | 人物、坐标 | `LocationMutation`（建档） | 校验错误 |
| `current(id)` | 人物 | `PlayerLocation` | `LocationMissingError` |
| `current_many(ids)` | 人物元组 | 保持顺序的位置元组 | `LocationMissingError` |
| `nearby_players(id)` | 人物 | 附近候选与分页上限 | `LocationMissingError` |
| `same_place(a, b)` | 两个位置 | 是否同地点/同空间 | 无 |
| `plan_space_change(command)` | 空间变更命令 | 位置变更元组 | `LocationConflictError`、`ValueError` |
| `change_space(command)` | 空间变更命令 | `SpaceChangeResult` | `LocationConflictError` |
| `plan_space_entry/evict_space` | 空间/参与者 | 位置变更元组 | `LocationConflictError` |
| `plan_rendezvous(user, leader, realm)` | 人物、领队、境界 | 会合变更元组 | `LocationConflictError` |
| `move(command)` | 单人移动 | `LocationMoveResult` | `LocationConflictError`、`LocationMissingError` |
| `move_many(command, guard_operations=...)` | 同行移动 | `GroupLocationMoveResult` | `LocationConflictError` |
| `committed_move_many(...)` | 回执键 | 已提交结果或 `None` | `LocationConflictError` |

## 错误出口

- `LocationError` 是基类；`LocationMissingError`、`LocationConflictError` 是唯一公开子类。
- 调用方只映射这三类；不读取内部异常文本做分支。
- 事务冲突先查已提交回执，能回放就回放，否则抛冲突。

## 调用方向

- 允许：`core/*`、`features/*`、`web/*`、`cmd/*` 从包顶层导入类型/错误/服务。
- 禁止：location 反向 import features/cmd/web。
- 位置写权限只在 core；features 和 web 不直接写位置表。

## 出口与测试

- 无 HTTP/命令出口；只暴露核心方法与公开契约。
- 领域判据：存档位置一致性、资源生产、同行/队伍、宗门空间等。
- 健康检查：`__all__` 名称可导入；没有内部模块跨包导入。
