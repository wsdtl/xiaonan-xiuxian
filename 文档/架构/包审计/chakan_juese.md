# features/chakan_juese

## 身份

- 包：`plugins/xiuxian/game/features/chakan_juese`
- owner：角色总览、公开资料、自己的名字
- 公开面：ViewUnavailable、CharacterOverviewError、CharacterOverviewFeature、CharacterOverviewMissingError、CharacterOverviewResult

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `public_profile(id)` | 人物 | 公开资料或 None | 无 |
| `own_name(id)` | 人物 | 名字 | Missing |
| `inspect(id)` | 人物 | 角色总览 | CharacterOverviewError |

## 边界

- 只读 character/location/asset 等公开面；不写角色状态。
- 页面/命令只展示结果，不重算属性。

## 出口与测试

- 无 HTTP/命令出口；由人物页/查看命令调用。
- 判据：人物页面、角色培养、队伍同行。
