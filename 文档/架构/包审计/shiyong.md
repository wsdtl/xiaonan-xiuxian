# features/shiyong

## 身份

- 包：`plugins/xiuxian/game/features/shiyong`
- owner：统一使用入口、类别解析、计划/重定向/执行
- 公开面：UseFailure、UseSyntax、UseUnknown、UseAction、UseChoiceError、UseDescription、UseError、UseGatewayFeature、UseOption、UsePlan、UsePort、UseProfile、UseRedirect、UseRequest

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter` | 人物/文本 | 使用入口 | UseFailure |
| `plan(request)` | UseRequest | 计划/重定向 | UseChoiceError |
| `execute(request)` | UseRequest | 执行结果 | UseFailure |

## 错误出口

- UseError 是玩法错误；UseFailure 可映射回执，UseUnknown 表示类别/物品未知。
- 具体使用动作由 UsePort 注册；feature 只解析和执行路由。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：shiyong 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由统一使用命令调用。
- 判据：服丹/特殊改造、道侣使用、物品使用。
