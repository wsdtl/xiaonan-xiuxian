# features/chuangjian_renwu

## 身份

- 包：`plugins/xiuxian/game/features/chuangjian_renwu`
- owner：创建人物文本解析、默认名、建档与结果投影
- 公开面：CharacterFailure、CreationUnknown、CharacterExistsError、CreateCharacterError、CreateCharacterFeature、CreateCharacterFormatError、CreateCharacterRequest、CreateCharacterResult、InvalidCreateCharacterError

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `create_from_text` | 文本/事件 | 建档结果 | CharacterFailure |
| `create(request)` | CreateCharacterRequest | 建档结果/回执 | CreateCharacterError |
| `initialize` | 无 | 默认出生/规则 | 规则错误 |

## 错误出口

- CreateCharacterError 是玩法错误；InvalidCreateCharacterError 是输入错误；CharacterExistsError 已建档；CharacterFailure 可映射回执。
- 角色创建事务在 core/character；feature 只做文本解析与入口。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：chuangjian_renwu 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由创建人物命令调用。
- 判据：角色创建、主人绑定、身份内部。
