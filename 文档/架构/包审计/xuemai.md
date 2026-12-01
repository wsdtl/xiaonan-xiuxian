# features/xuemai

## 身份

- 包：`plugins/xiuxian/game/features/xuemai`
- owner：血脉族谱查询、传位/继承投影
- 公开面：BloodlineFailure、SuccessionUnknown、GenealogyEntry、GenealogyQueryError、GenealogyView、SuccessionResult、XuemaiError、XuemaiFeature

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `genealogy(id, query)` | 人物/查询 | 族谱视图 | GenealogyQueryError |
| `succession(id, child, request)` | 人物/子嗣/请求 | 传位结果/回执 | BloodlineFailure/Conflict |

## 错误出口

- XuemaiError 是玩法错误；BloodlineFailure 可映射回执；SuccessionUnknown 表示继承目标/状态未知。
- 血脉/族谱/传位事务在 core/bloodline + character；feature 只做查询与投影。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：xuemai 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由血脉/传位命令调用。
- 判据：生育求子传位、角色培养、血脉数据。
