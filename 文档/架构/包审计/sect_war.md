# core/sect_war

## 身份

- 包：`plugins/xiuxian/game/core/sect_war`
- owner：宗门战挑战、接受/拒绝/撤回、战斗结算、历史与活动生命周期
- 公开面：SectChanged、SectWarFailure、SectWarUnknown、SectWarError、SectWarHistoryPage、SectWarService、SectWarStatus、SectWarView

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载宗门战规则 | 规则错误 |
| `challenge` | 挑战命令 | 战书/事务 | SectWarFailure |
| `accept_and_start` | 人物/请求 | 开战视图/回执 | SectWarFailure/SectChanged |
| `reject/withdraw` | 人物/请求 | 战书状态 | SectWarFailure |
| `current/lifecycle` | 人物/请求 | 当前战况 | SectWarFailure |
| `history/view` | 人物/页码/战号 | 历史/详情 | SectWarUnknown |

## 错误出口

- SectWarError 是基类；SectWarFailure 是可映射回执的业务失败，SectWarUnknown 表示战号/记录不存在，SectChanged 表示宗门状态已变。
- 开战/结算事务先查回执，再决定回放或抛冲突。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：sect_war 反向 import features/cmd/web。
- 战斗只提供结算；宗门战拥有战书、参与宗门与历史。

## 出口与测试

- 无 HTTP/命令出口；由宗门战命令和页面调用。
- 判据：宗门战启动/主动开战、战果事务、页面。
