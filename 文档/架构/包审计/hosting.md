# core/hosting

## 身份

- 包：`plugins/xiuxian/game/core/hosting`
- owner：托管会话、批次执行、取消/恢复、执行守卫与结算
- 公开面：HostingActivity、HostingError、HostingExecution、HostingService、HostingServiceStatus、HostingSession

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载托管活动/规则 | 规则错误 |
| `normalize_activities` | 活动列表 | 去重/规范化 | HostingError |
| `start/current/latest` | 人物/命令 | 托管会话 | HostingError |
| `cancel/resume` | 人物/请求 | 会话取消/恢复 | HostingError |
| `active_plans/claim_execution` | 无/人物 | 活动计划/执行认领 | HostingError |
| `set_next_batch/verify_execution/complete_execution` | 执行 | 批次推进/结算 | HostingError |
| `plan_execution_guard/authorize_execution` | 执行 | 状态/权限守卫 | HostingError |

## 错误出口

- HostingError 是本包业务错误；执行失败必须回写可恢复状态或结束会话。
- 托管不直接执行玩法；通过活动计划和守卫协调。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：hosting 反向 import features/cmd/web。
- 会话/执行写权限在本核心；命令只触发开始/停止/恢复。

## 出口与测试

- 无 HTTP/命令出口；由托管命令、调度器和活动恢复调用。
- 判据：托管批处理、启动恢复、行动组。
