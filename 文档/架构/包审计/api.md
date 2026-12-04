# api

## 身份

- 包：`api`
- owner：系统级平台入口、页面声明与装配、主人 session、公开/owner 页面壳
- 顶层公开面（`api/__init__.py`）：PageSpec、PageView、PlatformSession、PluginWeb、registry、require_csrf、require_owner、router
- 各子模块另有自己的公开面，按需 `from api.auth import ...` 直接取，不经包顶转发

## 公开函数/对象

| 模块 | 名称 | 职责 |
| --- | --- | --- |
| `pages` | `PageSpec` / `PageRegistry` / `registry` / `BUILTIN_PAGES` / `Access` | 页面身份与唯一注册表 |
| `page_contrib` | `PageContribution` / `PageView` / `declare_page` / `declare_view` / `install` | 页面声明（只登记）与装配（装进 router） |
| `decorators` | `PluginWeb` | 插件声明页面的唯一入口（`@PluginWeb.page` / `.view`） |
| `shell` | `render_page` / `render_public_portal` / `render_login_page` / `render_admin_page` / `PAGE_HEADERS` / `JSON_HEADERS` / `page_headers` / `CSP` | 平台页面壳与统一响应头 |
| `auth` | `PlatformAuth` / `PlatformSession` / `service` / `session_payload` / `owner_accounts` / `owner_internal_ids` / `parse_owner_entries` / `console_password` / `OwnerConfigError` | 主人列表、共享密码、进程内会话、登录限速 |
| `deps` | `current_session` / `require_owner` / `require_csrf` | FastAPI 鉴权依赖 |
| `router` | `router` | 平台路由总入口，由 launch 挂载 |
| `monitor` | `monitor` / `router` | 平台聊天台与消息流水 |
| `monitor_presentation` | — | 内部：消息 Markdown 与图片投影 |

## 边界

- api 只依赖 launch、message 的平台能力；不 import 游戏层与 assist_router。
- 页面声明与装配分离：`@PluginWeb.page` 只把页面记进 `page_contrib._DECLARATIONS`，**不碰 router**；
  `launch/load_router.py` 在所有模块导入完、挂载前调 `install(router)` 统一装配。
- 页面壳、CSRF、主人身份在此；游戏页面内容由插件声明。

## 出口与测试

- HTTP：`api/router` 由 launch 挂载。
- 判据：包边界、页面文档、页面模块契约、插件启动、身份内部。
