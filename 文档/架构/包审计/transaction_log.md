# core/transaction_log

## 身份

- 包：`plugins/xiuxian/game/core/transaction_log`
- owner：展示事务流水写入、过期清理与状态
- 公开面：RECEIPT_TTL_SECONDS、TransactionLogService、TransactionLogStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 打开流水库 | 文件/结构错误 |
| `write_record(...)` | 事务回执 | 写流水 | 文件错误 |
| `prune_expired(...)` | 时间/批量 | 删除过期流水数 | 文件错误 |
| `status()` | 无 | 流水状态 | 无 |

## 错误出口

- 无专用业务错误；文件/数据库错误向上抛。
- 流水只读展示事实，不改变游戏状态；过期清理由组合根/调度器调用。

## 调用方向

- 允许：组合根、database 提交后写入适配器使用。
- 禁止：transaction_log 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由数据库提交之后的展示流水写入。
- 判据：事务流水、启动/备份、页面监测。
