# features/zhuangpei

## 身份

- 包：`plugins/xiuxian/game/features/zhuangpei`
- owner：装配台候选范围、方案/装配码、导入编排
- 公开面：AssemblyFailure、AssemblyRequestConflict、CodeInvalid、EntryInvalid、ImportFormat、ImportUnknown、NotCreated、ReadUnknown、AssemblyCodeError、ZhuangpeiFeature、ZhuangpeiFeatureError、ZhuangpeiResult、decode、encode

## 公开函数

| 方法/函数 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `scopes/page` | 公开范围 | 候选/页面数据 | AssemblyFailure |
| `scheme/open_code/detail/content_page` | 构筑/码 | 方案/详情 | CodeInvalid/EntryInvalid |
| `current/import_code/import_from_text` | 人物/码 | 当前方案/导入结果 | Import/Conflict |
| `encode/decode` | 构筑/码 | 装配码 | AssemblyCodeError |

## 错误出口

- ZhuangpeiFeatureError 是基类；AssemblyFailure 是可映射回执的业务失败，Code/Import/Entry 各有子类。
- 只生成临时方案与装配码，不写玩家存档；页面只读/编辑草稿。

## 调用方向

- 允许：features、cmd、web 使用公开面。
- 禁止：zhuangpei 反向 import web/cmd；不写角色状态。

## 出口与测试

- 无 HTTP/命令出口；由装配台页面、装配码命令调用。
- 判据：装配台页面、战斗构筑、契约形状。
