# features/tuoguan

## 身份

- 包：`plugins/xiuxian/game/features/tuoguan`
- owner：托管开始/当前/恢复/取消、批次计划与执行认领投影
- 公开面：HostingFailure、HostingUnknown、HostingFeature、HostingFeatureError、HostingResult、HostingSession

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `start/current/resume/cancel` | 人物/请求 | 托管结果 | HostingFailure |
| `active_plans/claim_execution` | 无/会话 | 活动计划/执行 | HostingFailure |
| `verify_execution/complete_execution` | 执行 | 进度/结算 | HostingFailure |
| `plan_next_batch` | 领队输入 | 批次计划 | HostingFailure |

## 错误出口

- HostingFeatureError 是玩法错误；HostingFailure 可映射回执，HostingUnknown 表示会话/活动未知。
- 托管执行在 core/hosting；feature 只做命令入口和批次编排。

## 调用方向

- 允许：features、cmd、调度器使用公开面。
- 禁止：tuoguan 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由托管命令和调度器调用。
- 判据：托管批处理、活动恢复、行动组。
