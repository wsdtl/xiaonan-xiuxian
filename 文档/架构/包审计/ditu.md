# features/ditu

## 身份

- 包：`plugins/xiuxian/game/features/ditu`
- owner：公开地图总览、快照与观星投影
- 公开面：WorldMapFeature、WorldMapOverview

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `overview` | 无 | 区域/地点总览 | 规则错误 |
| `snapshot` | 无 | 世界地图快照 | 规则错误 |
| `astral/astral_phases` | 时间 | 观星状态/阶段 | 无 |

## 边界

- 只读 core/world、core/astral；不写位置。
- 页面只消费总览/快照；不重新计算地形。

## 调用方向

- 允许：features、web 使用公开面。
- 禁止：ditu 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由世界地图/观星页面调用。
- 判据：航道周期、世界地图页面、位置一致性。
