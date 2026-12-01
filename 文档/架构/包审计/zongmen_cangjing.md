# features/zongmen_cangjing

## 身份

- 包：`plugins/xiuxian/game/features/zongmen_cangjing`
- owner：宗门藏经阁页面、借阅槽、功法借阅投影
- 公开面：LibraryFailure、LibraryUnknown、CangjingAction、SectBorrowResult、SectTechnique、CangjingFeature、CangjingFeatureError、CangjingPage

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `page/page_actions` | 人物/页 | 藏经阁页面/动作 | FeatureError |
| `enter/borrow_slots` | 人物 | 进入/借阅槽 | Failure |
| `borrow` | 人物/请求 | 借阅结果 | LibraryFailure |

## 错误出口

- CangjingFeatureError 是玩法错误；LibraryFailure 是可映射回执的业务失败。
- 借阅写入在 core/sect_library；feature 只做页面与命令编排。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：zongmen_cangjing 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由藏经阁命令和页面调用。
- 判据：藏经阁事务、宗门页面。
