# message

## 身份

- 包：`message`
- owner：消息协议、Markdown 模板、渲染与通用发送出口
- 公开面：ActionCall、Header、MarkdownTemplate、MarkdownTemplateError、MessageGateway、PluginTemplates、RawImage、RawMedia、RawText、RenderedMessage、RenderedTemplate、SendAction、bind_gateway、coerce_message、markdown_literal、render_local_message、require_gateway、send

## 公开函数/对象

| 名称 | 职责 |
| --- | --- |
| RawText/RawImage/RawMedia | 原始消息载体 |
| RenderedMessage/RenderedTemplate/SendAction/ActionCall/Header | 渲染结果与动作 |
| MarkdownTemplate/PluginTemplates/markdown_literal | 模板与字面量 |
| coerce_message/render_local_message | 统一渲染入口 |
| MessageGateway/bind_gateway/require_gateway/send | 发送网关 |
| MarkdownTemplateError | 模板契约错误 |

## 边界

- 只做消息协议与渲染/发送；不知道游戏角色、页面或战斗。
- 具体驱动器通过 gateway 注入，不在协议层依赖 QQ 字段。

## 出口与测试

- 无 HTTP 路由；由 api/launch/adapter 发送出口调用。
- 判据：模板基础消息、模板动作调用、展示文本标点、页面模块契约。
