# features/jiezhi

## 身份

- 包：`plugins/xiuxian/game/features/jiezhi`
- owner：芥子空间进入/离开、权限校验、页面/动作投影
- 公开面：JiezhiError、JiezhiFeature、SPACE_TYPE、SpaceAction、SpaceBuilding、SpaceDefinition、SpaceDenial、SpaceEntryResult、SpaceView、space_failure

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `definition/actions/current/in_own_space` | 人物/无 | 空间定义/动作/当前 | JiezhiError |
| `authorize_command_space` | 人物/命令 | 准入/拒绝 | SpaceDenial |
| `view/enter/leave` | 人物/请求 | 页面/进出结果 | SpaceFailure |
| `can_join_sect_alone` | 人物 | 是否可单独入宗 | 无 |

## 错误出口

- JiezhiError 是玩法错误；SpaceFailure 可映射回执；SpaceDenial 表示命令空间准入拒绝。
- 空间切换/位置写入在 core/location + sect；feature 只做权限与编排。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：jiezhi 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由宗门空间命令调用。
- 判据：位置一致性、宗门设施、宗门页面。
