# core/gift

## 身份

- 包：`plugins/xiuxian/game/core/gift`
- owner：玩家资产赠送、目标解析与事务回执
- 公开面：CharacterMissing、GiftSyntax、InvalidQuantity、ItemAmbiguous、ItemMissing、GiftFailure、GiftUnknown、GiftError、GiftResult、GiftSendCommand、GiftService

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `resolve_target` | 人物/查询 | 目标 internal_id | CharacterMissing/GiftUnknown |
| `send(command)` | 赠送命令 | 转移结果/回执 | GiftFailure/Syntax/Item |

## 错误出口

- GiftError 是基类；GiftFailure 是可映射回执的业务失败，GiftUnknown 表示目标不存在。
- 物品/数量/品级有专用失败；库存扣减由 asset 事务组合。

## 调用方向

- 允许：core、features、cmd 从包顶层使用。
- 禁止：gift 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由赠送命令调用。
- 判据：物资事务、赠送命令/模板。
