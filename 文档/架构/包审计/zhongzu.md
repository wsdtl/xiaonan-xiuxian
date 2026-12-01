# features/zhongzu

## 身份

- 包：`plugins/xiuxian/game/features/zhongzu`
- owner：种族图鉴总览与单项查询
- 公开面：RaceEntry、RacePage、RaceOverview、ZhongzuFeature

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `overview` | 无 | 种族总览 | 规则错误 |
| `find(key)` | 种族键 | 种族条目或 None | 无 |

## 边界

- 只读 core/data、core/character 的种族定义；不写角色状态。
- 页面/命令只消费图鉴投影。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：zhongzu 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由种族命令/页面调用。
- 判据：角色创建、百科/种族页面。
