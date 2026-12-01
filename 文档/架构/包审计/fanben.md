# features/fanben

## 身份

- 包：`plugins/xiuxian/game/features/fanben`
- owner：反本/返还类使用入口与结果投影
- 公开面：FanbenConflictError、FanbenError、FanbenFeature、FanbenResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `change(id, request)` | 人物/请求 | 结果/回执 | FanbenError/Conflict |

## 错误出口

- FanbenError 是玩法错误；FanbenConflictError 表示并发/回执冲突。
- 状态/资产写入在 core/character + asset；feature 只做入口与结果投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：fanben 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由反本命令调用。
- 判据：角色改造、物资事务。
