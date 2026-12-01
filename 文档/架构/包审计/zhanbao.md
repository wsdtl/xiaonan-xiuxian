# features/zhanbao

## 身份

- 包：`plugins/xiuxian/game/features/zhanbao`
- owner：战报读取、我的战报分组、分享地址数据投影
- 公开面：BattleReportFeature、BattleReportViewError、MyReport、MyReportSections

## 公开函数

| 方法 | 输入 | 输出/副作用 | 错误 |
| --- | --- | --- | --- |
| `my_report_sections(id)` | 人物 | 我的战报分组 | 无 |
| `view(report_id, part)` | 战号/视图 | 战报载荷或 None | BattleReportViewError |
| `section_limit` | 无 | 分组上限 | 无 |

## 错误出口

- BattleReportViewError 携带 `内容损坏`/`已过期`/`画面无效`/`无战报` 等 reason；页面映射为 400/404。
- 只读战报库；不写战斗状态。

## 边界

- 依赖 core/database 的战报存储公开契约；不直接 import web。
- 战报详情页面只消费 feature 载荷。

## 出口与测试

- 无 HTTP/命令出口；由战报页面/数据接口、战报命令调用。
- 判据：战报页面、战果事务、页面模块。
