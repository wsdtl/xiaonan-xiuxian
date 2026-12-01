# features/xigen

## 身份

- 包：`plugins/xiuxian/game/features/xigen`
- owner：洗根/改根使用入口与结果投影
- 公开面：WashFailure、WashUnknown、XigenConflictError、XigenError、XigenFeature、XigenResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `change(id, request)` | 人物/请求 | 洗根结果/回执 | XigenError/Conflict/WashFailure |

## 错误出口

- XigenError 是玩法错误；XigenConflictError 表示并发；WashFailure 可映射回执，WashUnknown 表示目标/药品未知。
- 角色/资产写入在 core/character + asset；feature 只做入口与结果投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：xigen 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由洗根命令调用。
- 判据：角色改造、物资事务、服丹与特殊改造。
