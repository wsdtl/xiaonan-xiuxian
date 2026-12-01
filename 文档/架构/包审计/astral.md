# core/astral

## 身份

- 包：`plugins/xiuxian/game/core/astral`
- owner：航道周期、当前航段、阶段效果与时间计算
- 公开面：AstralError、AstralPhase、AstralService、AstralState、AstralStateError、AstralStatus

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载航道阶段/周期 | 规则错误 |
| `status()` | 无 | 服务状态 | 无 |
| `phases()` | 无 | 阶段列表 | 无 |
| `current(now)` | 时间 | 当前航段 | AstralStateError |
| `effect(name, now)` | 效果名/时间 | 效果系数 | AstralError |

## 错误出口

- AstralError 是基类；AstralStateError 表示时间/阶段状态不合法。
- 纯时间计算；不写玩家状态。

## 调用方向

- 允许：core、features、cmd、web 从包顶层使用。
- 禁止：astral 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由观星页面、战斗环境、采集等调用。
- 判据：航道周期、观星页面、战斗环境。
