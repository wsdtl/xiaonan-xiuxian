# core/innate_treasure

## 身份

- 包：`plugins/xiuxian/game/core/innate_treasure`
- owner：先天灵宝定义、收集、激活/装备与效果
- 公开面：InnateTreasure、InnateTreasureActivation、InnateTreasureCollection、InnateTreasureConflictError、InnateTreasureEffect、InnateTreasureError、InnateTreasureMutationPlan、InnateTreasureService、InnateTreasureStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize/status` | 无 | 装载灵宝规则 | 规则错误 |
| `treasures/resolve/effect_for` | 编号 | 定义/效果 | NotFound/Conflict |
| `collection/active/effect` | 人物 | 收集/当前/效果 | Conflict |
| `plan_active/plan_effect/plan_acquire/plan_equip` | 命令 | 变更计划 | Conflict |

## 错误出口

- InnateTreasureError 是基类；Conflict 表示并发/回执冲突。
- 灵宝状态写权限在本核心；页面只读谱系/效果。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：innate_treasure 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由灵宝命令、角色属性、战斗/宗门战调用。
- 判据：灵宝页面、角色资源、宗门战。
