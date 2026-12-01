# features/qiecuo

## 身份

- 包：`plugins/xiuxian/game/features/qiecuo`
- owner：切磋目标解析、战书与结果投影
- 公开面：DuelFailure、DuelUnknown、DuelChallenge、DuelError、DuelFeature、DuelResult、DuelStartCommand

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `resolve_target` | 人物/查询 | 目标 ID | DuelFailure/Unknown |
| `target_name` | 目标 | 名字 | 无 |
| `start/accept/reject/withdraw` | 人物/请求 | 战书/结果 | DuelFailure |

## 错误出口

- DuelFeatureError 在 core/duel；本 feature 将业务失败映射为回执。
- 切磋战书/结果事务在 core/duel；feature 只投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：qiecuo 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由切磋命令和页面调用。
- 判据：切磋主动开战、战果事务。
