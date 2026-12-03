# features/zongmen_shengchan

## 身份

- 包：`plugins/xiuxian/game/features/zongmen_shengchan`
- owner：宗门灵脉/灵田页面、地形选择/清除、收取投影
- 公开面：ProductionFailure、ProductionUnknown、SectProductionFeature、SectProductionFeatureError

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `terrain_options` | 设施类型 | 地形候选 | 无 |
| `terrain_name` | 产出池名 | 展示用地形名 | 无 |
| `enter/view` | 人物/设施 | 生产页面 | ProductionFailure |
| `collect/start/select_terrain/clear_terrain` | 人物/请求 | 生产操作 | ProductionFailure |

## 错误出口

- SectProductionFeatureError 是玩法错误；ProductionFailure 可映射回执。
- 生产写入在 core/sect_production；feature 只做页面与命令编排。

## 调用方向

- 允许：features、cmd 使用公开面。
- 禁止：zongmen_shengchan 反向 import web/cmd。

## 出口与测试

- 无 HTTP/命令出口；由宗门灵田命令和页面调用。
- 判据：资源生产事务、宗门页面。
