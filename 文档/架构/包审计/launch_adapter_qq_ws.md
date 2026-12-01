# launch/adapter/qq_ws

## 身份

- 包：`launch/adapter/qq_ws`
- owner：官方 QQ 网关 WebSocket 传输、intents、连接运行时与事件处理
- 公开面：QqGatewayRuntime、QqWsEventHandler、QqWsSession、QqWsSettings、QqWsStats、describe_intents、resolve_intents、runtime

## 公开对象

| 名称 | 职责 |
| --- | --- |
| QqGatewayRuntime/QqWsSession/QqWsSettings/QqWsStats | 连接运行时、会话、配置、统计 |
| QqWsEventHandler | 网关事件处理 |
| describe_intents/resolve_intents | intents 解释 |
| runtime | 当前连接运行时 |

## 边界

- 只负责官方网关 WebSocket 传输；命令/回复/目标在 qq_protocol，帧与连接在 websocket。
- 不直接写游戏存档；消息通过 adapter 公共入口分发。

## 出口与测试

- 无 HTTP 路由；由 launch 组合根装配。
- 判据：插件启动、身份内部、主人绑定。
