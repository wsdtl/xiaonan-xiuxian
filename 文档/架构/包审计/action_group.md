# core/action_group

## 身份

- 包：`plugins/xiuxian/game/core/action_group`
- owner：统一行动参与者、公共行动准入与状态守卫
- 公开面：ActionGroup、ActionGroupError、ActionGroupService、ActionGroupServiceStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载行动组规则 | 规则错误 |
| `common_actions/allows` | 行动名 | 公共行动/是否允许 | 无 |
| `require_common_action` | 行动/发起者 | 拒绝或通过 | ActionGroupError |
| `resolve/group_for_user` | 人物 | 行动组 | ActionGroupError |
| `plan_guard/participants` | 组/规则 | 状态守卫/参与者 | ActionGroupError |

## 错误出口

- ActionGroupError 表示成员、空间或规则准入失败。
- 只生成守卫计划；位置/活动事务由调用方组合。

## 调用方向

- 允许：core、features、cmd 从包顶层使用。
- 禁止：action_group 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由行动、托管、宗门战/同行调用。
- 判据：队伍同行、托管批处理、宗门战。
