# features/weizhi

## 身份

- 包：`plugins/xiuxian/game/features/weizhi`
- owner：当前位置、状态摘要、附近修士/地点、位置动作与道侣查看
- 公开面：CharacterPublicProfile、CompanionView、CurrentPositionView、StatusView、NearbyCultivatorPage、NearbyCultivatorView、NearbyOverview、NearbyWorldLocation、NearbyWorldLocations、PositionAction、PositionFeature

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `status_summary/current` | 人物 | 状态/当前位置 | 无 |
| `nearby_overview/nearby_cultivators/nearby_locations` | 人物 | 附近总览/修士/地点 | 无 |
| `nearby_enter/inspect_companion/inspect_cultivator` | 人物/目标 | 查看结果 | 业务错误 |
| `position_actions/nearby_*_actions` | 地点/查询 | 位置动作 | 规则错误 |

## 边界

- 只读 core/location、world、character、companion；不写位置。
- 页面/命令只渲染 feature 投影；动作按钮来自数据模板。

## 出口与测试

- 无 HTTP/命令出口；由位置/查看/附近命令和页面调用。
- 判据：位置一致性、人物页面、队伍同行。
