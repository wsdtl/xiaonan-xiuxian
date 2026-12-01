# assist_router

## 身份

- 包：`assist_router`
- owner：官方 QQ WS 入站到内部身份映射；不连接 NapCat
- 公开面：AssistRouterService、bind、router、service

## 公开函数/对象

| 名称 | 职责 |
| --- | --- |
| AssistRouterService | 官方机器人/平台用户与 internal_id 的映射服务 |
| bind | 注册身份解析器 |
| router | 辅助路由 HTTP 入口 |
| service | 进程内单例，import 时 bind |

## 边界

- 只做身份映射；不创建游戏用户、不写游戏存档。
- 游戏业务通过 launch.adapter.identity 端口读取 internal_id。
- import 时的 bind 是平台协议装配，不是游戏页面注册；解析失败返回空串，不拖垮 QQ 命令。

## 出口与测试

- HTTP：`assist_router.router`。
- 判据：插件启动、身份内部、主人绑定。
