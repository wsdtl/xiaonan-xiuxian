# core/sect_progress

## 身份

- 包：`plugins/xiuxian/game/core/sect_progress`
- owner：宗门贡献与等级进度快照
- 公开面：SectProgressError、SectProgressService、SectProgressSnapshot、SectProgressStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载进度规则 | 规则错误 |
| `status()` | 无 | 服务状态 | 无 |
| `snapshot(sect_id)` | 宗门 | 贡献/等级快照 | SectProgressError |

## 错误出口

- SectProgressError 表示宗门不存在或进度读取失败。
- 只读快照；不写宗门贡献。

## 调用方向

- 允许：core 宗门分支、features、cmd、web 从包顶层使用。
- 禁止：sect_progress 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由宗门页面/贡献相关命令调用。
- 判据：宗门贡献/等级、宗门页面。
