# core/database

## 身份

- 包：`plugins/xiuxian/game/core/database`
- owner：状态快照、位置/共享实体状态、幂等事务、原子提交、备份与空间事实读取
- 公开面：`BattleReportSink`、`replay_after_race`、`CommittedTransaction`、`DatabaseError`、`DatabaseMutation`、`DatabaseService`、`DatabaseStatus`、`IdempotencyConflictError`、`LocationMutation`、`LocationRecord`、`MutationChange`、`NearbyLocationRecord`、`SettlementTransactionPlan`、`SpatialFactsReader`、`SharedConstraintError`、`SharedEntityMutation`、`SharedEntityRecord`、`SharedMemberMutation`、`SharedMemberRecord`、`StateAddress`、`StateConflictError`、`StateMutation`、`StateSnapshot`、`StoredSpatialFacts`、`TransactionCommand`、`TransactionReceipt`、`open_request_connections`、`read_saved_spatial_facts`、`BattleReportStore`、`BattleReportExpiredError`、`BattleReportRow`、`BattleReportSummary`、`backup_database`、`start_backup`

## 公开函数

| 函数/方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 建表、校验版本、状态 | `DatabaseError` |
| `status()` | 无 | `DatabaseStatus` | 无 |
| `get/scan_state_types/list_for_user` | 地址/类型/用户 | 只读快照 | 参数错误 |
| `get_location/get_locations` | 人物 | 位置记录 | 无 |
| `get_shared_entity/list_shared_entities` | 实体键 | 共享状态 | 无 |
| `nearby_locations/space_locations` | 空间范围 | 候选位置 | 无 |
| `commit(command)` | `TransactionCommand` | 原子提交回执 | `StateConflictError`、`IdempotencyConflictError`、`SharedConstraintError` |
| `committed_transaction(...)` | 人物/请求 | 已提交回执或 `None` | `DatabaseError` |
| `close()` | 无 | 关闭连接 | 无 |
| `backup_database/start_backup` | 路径/调度 | 备份 | 文件错误 |

## 错误出口

- `DatabaseError` 是基类；状态冲突、幂等冲突、共享约束各有明确子类。
- `DatabaseMutation` 是提交输入的抽象；调用方不直接执行 SQL。
- 组合根注入事务 planner/validator；数据库不解释玩法规则。

## 调用方向

- 允许：core 服务、features、compositions 通过包顶层使用 `DatabaseService` 与契约。
- 禁止：database 反向 import features/cmd/web。
- 写事务只能经 `commit`；不是每个 feature 自己开连接写表。

## 出口与测试

- 无 HTTP/命令出口；由组合根和领域服务调用。
- 判据：存档位置一致性、事务边界、幂等回放、发布包启动。

`iter_saved_spatial_facts` 按键读取同一只读快照中的位置和主体事实，供启动与备份核验逐条消费。
