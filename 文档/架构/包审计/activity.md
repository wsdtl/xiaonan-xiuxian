# core/activity

## 身份

- 包：`plugins/xiuxian/game/core/activity`
- owner：异步玩法公共生命周期、阶段与活动事实
- 公开面：ACTIVITY_PHASES、ActivityFacts、ActivityLifecycle、ActivityLifecycleService、ActivityLifecycleStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 初始化生命周期服务 | 规则错误 |
| `status()` | 无 | 服务状态 | 无 |
| `view(facts)` | 活动事实 | 生命周期视图 | 契约错误 |

## 错误出口

- 无专用 Error 类；非法阶段/事实抛契约错误。
- 只解释生命周期，不执行具体玩法。

## 调用方向

- 允许：core 活动服务、features、cmd 从包顶层使用。
- 禁止：activity 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由采集/闭关/探险等活动服务使用。
- 判据：活动恢复、托管、闭关/采集。
