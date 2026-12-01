# features/maintenance

## 身份

- 包：`plugins/xiuxian/game/features/maintenance`
- owner：日志 TTL 与活动记录阈值清理
- 公开面：MaintenanceFeature、MaintenanceReport

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `run_due` | 当前时间 | 清理报告 | 文件/数据库错误 |

## 边界

- 只做定期清理，不读玩家状态、不写业务规则。
- 活动记录保留阈值由 core/activity 声明；maintenance 只执行。

## 调用方向

- 允许：组合根/调度器调用。
- 禁止：maintenance 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由调度任务调用。
- 判据：活动恢复、事务流水、启动/备份。
