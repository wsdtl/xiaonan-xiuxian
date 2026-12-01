# features/zongmen_zhan

## 身份

- 包：`plugins/xiuxian/game/features/zongmen_zhan`
- owner：宗门战挑战/接受/拒绝/撤回/当前/详情与动作投影
- 公开面：SectWarFailure、SectWarUnknown、SectWarAction、SectWarError、SectWarFeature、SectWarHistoryPage、SectWarView

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `challenge/accept/reject/withdraw` | 人物/请求 | 战书/战况 | SectWarFailure |
| `current/view` | 人物/战号 | 当前/详情 | Failure/Unknown |
| `actions(status)` | 状态 | 可用动作 | 无 |

## 错误出口

- SectWarError 是玩法错误；SectWarFailure/Unknown 来自 core/sect_war，可映射回执。
- 宗门战战书/结算在 core/sect_war；feature 只做命令与页面投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：zongmen_zhan 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由宗门战命令和页面调用。
- 判据：宗门战启动/主动开战、战果事务、页面。
