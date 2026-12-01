# core/sect_library

## 身份

- 包：`plugins/xiuxian/game/core/sect_library`
- owner：宗门藏经阁功法、借阅、有效修炼加成
- 公开面：SectBorrowPlan、SectBorrowResult、SectLibraryConflictError、SectLibraryError、SectLibraryMembershipError、SectLibraryService、SectLibraryStatus、SectLibraryView、SectTechnique、SectTechniqueLookupError

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `initialize()` | 无 | 装载藏经阁规则 | 规则错误 |
| `view(id)` | 人物 | 藏经阁视图 | Membership |
| `resolve_technique(id, name)` | 人物/功法 | 功法 | Lookup/Membership |
| `borrow_target/commit_borrow` | 借阅请求 | 借阅计划/回执 | Conflict/Membership |
| `effective_cultivation` | 人物 | 有效修炼加成 | 规则错误 |
| `replay_borrow` | 请求 | 已提交借阅 | Conflict |

## 错误出口

- SectLibraryError 是基类；Membership、Lookup、Conflict 分别对应未入宗、功法不存在、并发。
- 借阅写入只在本核心事务内完成；页面只读。

## 调用方向

- 允许：core 宗门分支、features、cmd、web 从包顶层使用。
- 禁止：sect_library 反向 import features/cmd/web。

## 出口与测试

- 无 HTTP/命令出口；由藏经阁命令和宗门页面调用。
- 判据：藏经阁事务、宗门战/角色培养。
