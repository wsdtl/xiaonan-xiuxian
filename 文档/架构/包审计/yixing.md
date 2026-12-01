# features/yixing

## 身份

- 包：`plugins/xiuxian/game/features/yixing`
- owner：易形/化形使用入口与结果投影
- 公开面：ShapeFailure、ShapeUnknown、YixingConflictError、YixingError、YixingFeature、YixingResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `change(id, request)` | 人物/请求 | 易形结果/回执 | YixingError/Conflict/ShapeFailure |

## 错误出口

- YixingError 是玩法错误；YixingConflictError 表示并发；ShapeFailure 可映射回执，ShapeUnknown 表示目标/药品未知。
- 状态/资产写入在 core/character + asset；feature 只做入口与结果投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：yixing 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由易形/化形命令调用。
- 判据：角色改造、服丹与特殊改造。
