# features/duihuan

## 身份

- 包：`plugins/xiuxian/game/features/duihuan`
- owner：兑换码解析、奖励/抽取、兑换事务投影
- 公开面：ExchangeFailure、ExchangeUnknown、DuihuanConflictError、DuihuanError、DuihuanFeature、DuihuanResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `redeem(command)` | 兑换命令 | 兑换结果/回执 | DuihuanError/Conflict/ExchangeFailure |

## 错误出口

- DuihuanError 是玩法错误；DuihuanConflictError 表示并发/回执冲突；ExchangeFailure 可映射回执，ExchangeUnknown 表示码不存在。
- 奖励发放事务由 core/asset + character 完成；feature 只解析与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：duihuan 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由兑换码命令调用。
- 判据：物资事务、兑换码、角色资源。
