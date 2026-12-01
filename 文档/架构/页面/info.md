# 玩法说明

## 身份

- key：`info`
- 路由：`/info`
- 菜单：资料
- 版式：`full`
- 页面清单：`plugins/xiuxian/game/web/contributions.py`

## 代码

| 层 | 位置 |
| --- | --- |
| 正文 | `info.html` |
| 数据 | 无 |
| 模块 | `tool/info/app.js` |
| 样式 | `tool/info/style.css` |

## 状态

页内导航、FAQ 展开与入场动画；网页公开命令写在 FAQ。

纯静态说明页，不发数据请求；网页资源公开/关闭命令在此说明。

## 边界

- 页面只投影和交互，不写存档、不重判玩法规则。
- 数据只从当前页面路径的 `/data` 取；公开范围失效时保留禁用项，不静默换人。
- 页面路由、菜单、正文、模块、样式由框架从 PageContribution 装配。
- 聊天命令不是页面出口；页面只给命令原文。

## 阅读顺序

1. `contributions.py` 的本页 PageSpec 与资源；
2. 本页数据模块的公开端点；
3. 本页模板；
4. 本页 `app.js` 的 `mount(root, ctx)` 与状态保护；
5. 本页样式；
6. `tests/判据/架构/页面模块契约.py`、`tests/判据/架构/插件启动.py` 及对应领域判据。
