# features/zengsong

## 身份

- 包：`plugins/xiuxian/game/features/zengsong`
- owner：赠送入口、目标解析/名称、发送投影
- 公开面：GiftFailure、GiftUnknown、GiftEntry、GiftError、GiftFeature、GiftResult、GiftSendCommand

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `enter` | 人物/文本 | 赠送入口 | GiftError |
| `resolve_target/target_name` | 人物/查询 | 目标 ID/名字 | GiftFailure |
| `send(command)` | 赠送命令 | 结果/回执 | GiftFailure |

## 错误出口

- 复用 core/gift 的 GiftError；GiftFailure 可映射回执，GiftUnknown 表示目标未知。
- 资产转移事务在 core/gift + asset；feature 只做入口与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：zengsong 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由赠送命令调用。
- 判据：物资事务、赠送命令/模板。
