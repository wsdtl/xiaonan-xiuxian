# features/hunpei

## 身份

- 包：`plugins/xiuxian/game/features/hunpei`
- owner：婚配/生育请求、应答、分娩与新生儿投影
- 公开面：BirthFailure、BirthUnknown、BirthAsk、BirthDeniedError、BirthRequestRow、BirthRequestStore、BirthRequestView、BirthRespond、BirthResult、BirthView、HunpeiError、HunpeiFeature、Newborn

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `view` | 人物 | 生育页面 | HunpeiError |
| `ask/respond` | 人物/目标/请求 | 请求/应答 | BirthFailure/Denied |
| `birth` | 人物/请求 | 分娩结果 | BirthFailure/Conflict |
| `pending` | 人物 | 待应答请求 | 无 |
| `companion_dna` | 道侣 | DNA | 无 |

## 错误出口

- HunpeiError 是玩法错误；BirthFailure 可映射回执，BirthDeniedError 表示明确拒绝。
- 生育/传位事务在 core/character + bloodline；feature 只做请求编排与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：hunpei 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由婚配/生育命令调用。
- 判据：生育求子传位、角色培养、血脉数据。
