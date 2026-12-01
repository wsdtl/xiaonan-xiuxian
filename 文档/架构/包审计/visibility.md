# core/visibility

## 身份

- 包：`plugins/xiuxian/game/core/visibility`
- owner：网页资源公开开关与公开名单
- 公开面：`VisibilityError`、`VisibilityConflictError`、`VisibilityScope`、`VisibilityService`

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 校验数据库/角色依赖 | `RuntimeError` |
| `status()` | 无 | 是否初始化 | 无 |
| `is_public(id)` | 人物 | 是否公开 | 未初始化 `RuntimeError` |
| `scopes()` | 无 | 已公开人物与名称 | 未初始化 `RuntimeError` |
| `set_public(id, request_id, enabled)` | 人物、请求、目标状态 | 幂等提交并返回目标状态 | `VisibilityError`、`VisibilityConflictError` |

## 错误出口

- `VisibilityError` 是业务错误基类。
- 请求编号冲突、状态已变化用 `VisibilityConflictError`；未建档用 `VisibilityError("未建档")`。
- 先查已提交回执；回放不匹配才抛冲突。

## 调用方向

- 允许：features/wangye、web 公开范围选择、命令层。
- 禁止：visibility 反向 import features/cmd/web。
- 公开开关事实只在本核心解释；页面只读取公开名单。

## 出口与测试

- 无 HTTP 页面；QQ 命令与 web 数据接口读取本服务。
- “网页资源开关”独立页已删除；命令仍在。
- 判据覆盖公开/关闭、未建档、幂等回放和范围失效。
