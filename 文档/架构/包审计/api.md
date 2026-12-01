# api

## 身份

- 包：`api`
- owner：系统级平台入口、页面注册、主人 session、公开/owner 页面壳
- 公开面：BUILTIN_PAGES、Access、CSRF_HEADER_NAME、OwnerConfigError、PageContribution、PageRegistry、PageView、PageSpec、PlatformSession、SESSION_COOKIE_NAME、SESSION_TTL_SECONDS、auth_service、console_password、current_session、grouped_pages、mount_plugin_pages、mount_plugin_views、owner_accounts、owner_internal_ids、owner_pages、page_specs、parse_owner_entries、public_pages、register_page、registry、resolve_account_internal_id、require_csrf、require_owner、router、session_payload

## 公开函数/对象

| 名称 | 职责 |
| --- | --- |
| PageSpec / PageContribution / PageView | 页面声明与动态详情契约 |
| PageRegistry / registry / register_page | 框架唯一页面注册表 |
| mount_plugin_pages / mount_plugin_views | 框架挂载插件页面/视图 |
| BUILTIN_PAGES / page_specs / grouped_pages | 内置页与分组投影 |
| public_pages / owner_pages | 公开/主人页面过滤 |
| PlatformSession / auth_service / current_session | 会话读取 |
| require_owner / require_csrf | 主人/CSRF 依赖 |
| owner_accounts / owner_internal_ids / parse_owner_entries | 主人配置解析 |
| console_password / resolve_account_internal_id / session_payload | 登录与 session 载荷 |
| Access / OwnerConfigError / CSRF_HEADER_NAME / SESSION_* | 访问与安全常量/错误 |

## 边界

- api 只依赖 launch、message 的平台能力；不 import 游戏层与 assist_router。
- 页面注册权在 api；插件 import 不写全局注册表。
- 页面壳、CSRF、主人身份在此；游戏页面内容由插件声明。

## 出口与测试

- HTTP：`api/router` 由 launch 挂载。
- 判据：包边界、页面文档、页面模块契约、插件启动、身份内部。
