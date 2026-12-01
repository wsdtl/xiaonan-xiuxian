# features/wangye

## 身份

- 包：`plugins/xiuxian/game/features/wangye`
- owner：把网页公开核心编排成玩法 feature
- 公开面：`VisibilityError`（再导出）、`WangyeFeature`、`WangyeScope`

公开名必须在包 `__all__` 中可导入；不通过内部模块导入。

## 公开函数

| 方法 | 输入 | 输出 | 错误 |
| --- | --- | --- | --- |
| `is_public(id)` | 人物 | 是否公开 | 核心错误 |
| `scopes()` | 无 | `WangyeScope` 列表 | 核心错误 |
| `set_public(id, request_id, enabled)` | 人物、请求、目标状态 | 目标状态 | 核心错误 |

## 边界

- 只做核心到玩法投影，不自己读写数据库。
- 不反向 import cmd/web。
- web 公开范围选择只认 `WangyeScope`，不碰核心实体。
- 页面已不使用“网页资源开关”独立页；命令仍通过本 feature 或核心。

## 出口与测试

- 无 HTTP/命令出口；由 web 数据接口和命令调用。
- 判据覆盖公开名单、撤销后的空清单和未建档。
