# launch.adapter

## 身份

- 包：`launch.adapter`
- owner：通信框架的协议中立公共 API、命令守卫、适配器注册、发送上下文
- 公开面：AdapterHttpMount、AdapterSpec、BaseAdapter、BaseMessageHandler、CommandGuardContext、CommandGuardDecision、Depends、MENTION_DEFAULT、MENTION_NONE、MENTION_SENDER、MessageContext、MessageHandler、ReplyTarget、SendOptions、SendRequest、available_adapter_specs、current_message_context、current_reply_target、dispatch_local_message、enabled_adapter_names、enabled_adapter_specs、register_command_guard、registered_command_guards、run_command_guards、unregister_command_guard

## 公开函数/对象

| 名称 | 职责 |
| --- | --- |
| BaseAdapter/BaseMessageHandler | 驱动器/消息处理器基类 |
| AdapterSpec/AdapterHttpMount/available_adapter_specs/enabled_adapter_* | 适配器注册与启用 |
| MessageHandler/Depends/MessageContext/ReplyTarget/SendOptions/SendRequest | 命令上下文与发送参数 |
| CommandGuard* / register/run/unregister | 命令守卫 |
| MENTION_* / current_* | 提及与当前上下文 |
| dispatch_local_message | 向本地驱动器分发 |

## 边界

- 只做协议中立 API；QQ 字段必须从 launch.adapter.qq_protocol.depends 显式取。
- 业务从本包导入，驱动器内部才用具体子模块；不反向 import 游戏层。

## 出口与测试

- 无 HTTP 路由；由 api/assist_router/游戏命令层使用。
- 判据：插件启动、页面模块契约、身份内部、主人绑定。
