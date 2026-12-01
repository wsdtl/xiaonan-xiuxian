# core/cultivation_transfer

## 身份

- 包：`plugins/xiuxian/game/core/cultivation_transfer`
- owner：修为转移的规则值、丹药/地点/最低等级
- 公开面：CultivationTransferError、CultivationTransferService、CultivationTransferStatus、CultivationTransferValues

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载转移规则 | 规则错误 |
| `values(...)` | 来源/目标/数量 | 转移数值 | CultivationTransferError |
| `medicine_id/location_function/minimum_level/guard_rule` | 无 | 规则入口 | 无 |

## 错误出口

- CultivationTransferError 表示转移规则不允许或数值非法。
- 只提供规则/数值；修为扣减与目标增加由角色/事务组合。

## 调用方向

- 允许：core、features、cmd 从包顶层使用。
- 禁止：cultivation_transfer 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由夺元/修为转移命令调用。
- 判据：角色培养、夺元/修为事务。
