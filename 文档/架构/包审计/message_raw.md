# message/raw

## 身份

- 包：`message/raw`
- owner：没有合适模板时使用的默认消息载体
- 公开面：RawImage、RawMedia、RawText

## 公开对象

| 名称 | 职责 |
| --- | --- |
| RawText | 原始文本消息 |
| RawImage | 原始图片消息 |
| RawMedia | 原始媒体消息 |

## 边界

- 只定义消息载体，不渲染模板、不发送。
- 由 message 的渲染/发送出口消费；不依赖游戏层。

## 出口与测试

- 无 HTTP 路由；由 message 渲染/发送调用。
- 判据：模板基础消息、页面模块契约。
