# launch/adapter/qq_protocol

## 身份

- 包：`launch/adapter/qq_protocol`
- owner：QQ 协议上下文、发送目标与依赖读取
- 公开面：QqSendTarget、current_qq_event、current_qq_event_id、current_qq_event_type、current_qq_group_openid、current_qq_interaction_id、current_qq_message_id、current_qq_payload、current_qq_platform_user_id、current_qq_send_target、qq_group_target、qq_private_target

## 公开对象

| 名称 | 职责 |
| --- | --- |
| current_qq_* | 当前事件/消息/群/平台用户/发送目标的依赖读取 |
| QqSendTarget/qq_group_target/qq_private_target | QQ 发送目标构造 |

## 边界

- 只导出业务需要的 QQ 字段；opcode/心跳/重连在 qq_ws，帧与连接在 launch.adapter.websocket。
- 本包保持精简，避免命令注册时拉入整条 QQ 实现链。

## 出口与测试

- 无 HTTP 路由；由 QQ 命令与驱动器内部使用。
- 判据：身份内部、主人绑定、模板动作调用。
