# core/save_integrity

## 身份

- 包：`plugins/xiuxian/game/core/save_integrity`
- owner：人物/位置/空间记录一致性核对、位置事务校验与备份验收
- 公开面：SaveIntegrityError、SaveIntegrityIssue、SaveIntegrityReport、SaveIntegrityService

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 启动时只读核对并注册事务校验 | SaveIntegrityError |
| `inspect_backup(path)` | 备份路径 | 核对报告 | 文件/结构错误 |
| `accept_backup(path)` | 备份路径 | 是否可接受 | 文件/结构错误 |

## 错误出口

- SaveIntegrityError 表示存档结构/一致性失败；报告列出具体 issue。
- 只读核对和事务校验；不修数据、不写业务状态。

## 调用方向

- 允许：组合根、database 初始化、测试/备份工具使用。
- 禁止：save_integrity 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由启动和备份流程调用。
- 判据：存档位置一致性、插件启动、发布包。
